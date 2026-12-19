"""Tally export: the XML parses, vouchers balance, GST splits by state, names are escaped, and the
download is reachable by the owner and their accountant only."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("BILLBO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from billbo import db, server, tally  # noqa: E402
from billbo.workspace import Invalid  # noqa: E402

ANIL, LAKSHMI, PRAKASH, RAMESH = 4, 5, 6, 1  # Anil: 2 intra + 1 inter bill; Lakshmi: 1 bill waiting review
MEERA, SURESH = 2, 1  # Meera's firm has Anil, Lakshmi, Prakash; Suresh's has Ramesh


def vouchers_of(xml_text):
    root = ET.fromstring(xml_text)
    return root, root.findall("./BODY/IMPORTDATA/REQUESTDATA/TALLYMESSAGE/VOUCHER")


def lines_of(v):
    return {e.findtext("LEDGERNAME"): (Decimal(e.findtext("AMOUNT")), e.findtext("ISDEEMEDPOSITIVE"))
            for e in v.findall("ALLLEDGERENTRIES.LIST")}


class TallyTests(unittest.TestCase):
    def setUp(self):
        db.reset()
        self.period = db.demo_period().strftime("%Y-%m")

    def owner(self, oid):
        return db.one("SELECT * FROM owners WHERE id=?", (oid,))

    def add_bill(self, oid, **kw):
        b = dict(direction="sale", party="X", party_gstin="29XXXXX0000X1Z1", invoice="INV/1",
                 date=self.period + "-10", taxable=1000, gst=180, route="intra", status="posted")
        b.update(kw)
        return db.run("INSERT INTO bills(owner_id,direction,party,party_gstin,invoice,date,taxable,gst,route,status,"
                      "confidence,problems,ts) VALUES(?,?,?,?,?,?,?,?,?,?,1,'[]',0)",
                      (oid, b["direction"], b["party"], b["party_gstin"], b["invoice"], b["date"], b["taxable"],
                       b["gst"], b["route"], b["status"]))

    def test_envelope_counts_and_balance(self):
        text, s = tally.vouchers(self.owner(ANIL), self.period)
        root, vs = vouchers_of(text)
        self.assertEqual(root.findtext("HEADER/TALLYREQUEST"), "Import Data")
        self.assertEqual(root.findtext("BODY/IMPORTDATA/REQUESTDESC/REPORTNAME"), "Vouchers")
        self.assertEqual((len(vs), s["purchases"], s["sales"]), (3, 2, 1))
        for v in vs:
            amounts = [Decimal(a.text) for a in v.findall("ALLLEDGERENTRIES.LIST/AMOUNT")]
            self.assertEqual(sum(amounts), 0, "debits must equal credits")
            for e in v.findall("ALLLEDGERENTRIES.LIST"):  # debits negative + deemed positive; credits the reverse
                self.assertEqual(e.findtext("ISDEEMEDPOSITIVE"), "Yes" if Decimal(e.findtext("AMOUNT")) < 0 else "No")
                self.assertRegex(e.findtext("AMOUNT"), r"^-?\d+\.\d{2}$")
            self.assertRegex(v.findtext("DATE"), r"^\d{8}$")
            self.assertEqual(v.findtext("VOUCHERNUMBER"), v.findtext("REFERENCE"))
            self.assertEqual(v.findtext("VOUCHERTYPENAME"), v.get("VCHTYPE"))

    def test_gst_split_intra_and_inter_state(self):
        _, vs = vouchers_of(tally.vouchers(self.owner(ANIL), self.period)[0])
        by_inv = {v.findtext("VOUCHERNUMBER"): v for v in vs}
        # Vidyut Wires, Karnataka to Karnataka: purchase, CGST + SGST, both debits
        intra = lines_of(by_inv["VW/3301"])
        self.assertEqual(intra["Vidyut Wires Pvt Ltd"], (Decimal("94400.00"), "No"))
        self.assertEqual(intra["Purchase"], (Decimal("-80000.00"), "Yes"))
        self.assertEqual(intra["Input CGST"], (Decimal("-7200.00"), "Yes"))
        self.assertEqual(intra["Input SGST"], (Decimal("-7200.00"), "Yes"))
        self.assertNotIn("Input IGST", intra)
        # Goa Switchgear, Goa to Karnataka: IGST only
        inter = lines_of(by_inv["GS/118"])
        self.assertEqual(inter["Input IGST"], (Decimal("-9000.00"), "Yes"))
        self.assertFalse({"Input CGST", "Input SGST"} & set(inter))
        self.assertEqual(by_inv["GS/118"].findtext("PLACEOFSUPPLY"), "Karnataka")
        # a sale: the customer is debited, sales and output tax credited
        sale = lines_of(by_inv["AE/221"])
        self.assertEqual(sale["Manipal Builders"], (Decimal("-141600.00"), "Yes"))
        self.assertEqual(sale["Sales"], (Decimal("120000.00"), "No"))
        self.assertEqual(sale["Output CGST"], (Decimal("10800.00"), "No"))
        self.assertEqual(by_inv["AE/221"].find("ALLLEDGERENTRIES.LIST/BILLALLOCATIONS.LIST/NAME").text, "AE/221")

    def test_odd_paisa_still_balances(self):
        bill = {"direction": "sale", "taxable": 100.01, "gst": 18.01, "party_gstin": "29A", "invoice": "1"}
        lines = dict(tally.voucher_lines(bill, "29B", "P"))
        self.assertEqual((lines["Output CGST"], lines["Output SGST"]), (Decimal("9.00"), Decimal("9.01")))
        self.assertEqual(lines["P"], Decimal("-118.02"))

    def test_escaping_and_void_and_review(self):
        self.add_bill(ANIL, party='Shah & Sons <"Wholesale">', party_gstin="27SHAHS1111S1Z1", invoice="S&S/9")
        self.add_bill(ANIL, invoice="VOID/1", status="void")
        self.add_bill(ANIL, party="Ravi Kannada ಅಂಗಡಿ", party_gstin="29RAVIK2222R1Z2", invoice="R/1")
        text, s = tally.vouchers(self.owner(ANIL), self.period)
        self.assertIn("Shah &amp; Sons &lt;", text)
        self.assertTrue(text.isascii())  # non-ASCII goes as character references
        _, vs = vouchers_of(text)
        names = {v.findtext("PARTYLEDGERNAME") for v in vs}
        self.assertIn('Shah & Sons <"Wholesale">', names)
        self.assertIn("Ravi Kannada ಅಂಗಡಿ", names)
        self.assertNotIn("VOID/1", {v.findtext("VOUCHERNUMBER") for v in vs})
        self.assertEqual((len(vs), s["left_out"]["void"]), (5, 1))
        # Shah & Sons is in Maharashtra: IGST on a sale from Karnataka
        shah = next(v for v in vs if v.findtext("VOUCHERNUMBER") == "S&S/9")
        self.assertIn("Output IGST", lines_of(shah))
        self.assertEqual(shah.findtext("PLACEOFSUPPLY"), "Maharashtra")
        # Lakshmi's fabric bill waits for review: out by default, in when asked
        self.assertEqual(tally.vouchers(self.owner(LAKSHMI), self.period)[1]["vouchers"], 2)
        text, s = tally.vouchers(self.owner(LAKSHMI), self.period, include_review=True)
        self.assertEqual(s["vouchers"], 3)
        self.assertIn("waiting for review", text)

    def test_period_filter(self):
        self.add_bill(ANIL, invoice="OLD/1", date="2020-01-15")
        self.assertEqual(tally.vouchers(self.owner(ANIL), self.period)[1]["vouchers"], 3)
        self.assertEqual(tally.vouchers(self.owner(ANIL), "2020-01")[1]["vouchers"], 1)
        self.assertEqual(tally.vouchers(self.owner(ANIL), "all")[1]["vouchers"], 4)
        self.assertEqual(tally.default_period(), self.period)
        with self.assertRaises(Invalid):
            tally.vouchers(self.owner(ANIL), "2026-13")

    def test_masters(self):
        self.add_bill(ANIL, party="Shah & Sons", party_gstin="27SHAHS1111S1Z1", invoice="S/1")
        self.add_bill(ANIL, party="Shah & Sons", party_gstin="24SHAHS1111S1Z9", invoice="S/2")  # same name, other GSTIN
        text, s = tally.masters(self.owner(ANIL), self.period)
        root = ET.fromstring(text)
        self.assertEqual(root.findtext("BODY/IMPORTDATA/REQUESTDESC/REPORTNAME"), "All Masters")
        led = {lg.get("NAME"): lg for lg in root.iter("LEDGER")}
        self.assertEqual(led["Goa Switchgear"].findtext("PARENT"), "Sundry Creditors")
        self.assertEqual(led["Goa Switchgear"].findtext("PARTYGSTIN"), "30GOASW3344G1Z1")
        self.assertEqual(led["Goa Switchgear"].findtext("LEDSTATENAME"), "Goa")
        self.assertEqual(led["Manipal Builders"].findtext("PARENT"), "Sundry Debtors")
        self.assertIn("Shah & Sons (27SHAHS1111S1Z1)", led)
        self.assertIn("Shah & Sons (24SHAHS1111S1Z9)", led)
        self.assertEqual(led["Input IGST"].findtext("PARENT"), "Duties & Taxes")
        self.assertEqual(led["Output CGST"].findtext("GSTDUTYHEAD"), "Central Tax")
        self.assertEqual(led["Sales"].findtext("PARENT"), "Sales Accounts")
        # every ledger a voucher uses is in the masters file
        _, vs = vouchers_of(tally.vouchers(self.owner(ANIL), self.period)[0])
        used = {e.text for v in vs for e in v.iter("LEDGERNAME")}
        self.assertLessEqual(used, set(led))


class TallyHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.url = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        db.reset()

    def call(self, path, body=None, cookie=None):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Cookie": cookie} if cookie else {})},
                                     method="POST" if body is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.read().decode(), r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(), e.headers

    def login(self, role, uid):
        return self.call("/api/v2/signin", {"role": role, "id": uid})[2]["Set-Cookie"].split(";")[0]

    def test_owner_and_accountant_download(self):
        anil = self.login("owner", ANIL)
        code, text, hdr = self.call("/api/v2/export/tally.xml", cookie=anil)
        self.assertEqual(code, 200)
        self.assertIn("attachment", hdr["Content-Disposition"])
        self.assertIn(".xml", hdr["Content-Disposition"])
        self.assertEqual(len(vouchers_of(text)[1]), 3)
        code, text, _ = self.call("/api/v2/export/tally_masters.xml", cookie=anil)
        self.assertIn("All Masters", text)
        self.assertEqual(self.call("/api/v2/export/tally.xml?period=nope", cookie=anil)[0], 400)
        meera = self.login("accountant", MEERA)
        code, text, hdr = self.call(f"/api/v2/export/tally.xml?owner_id={LAKSHMI}&review=include", cookie=meera)
        self.assertEqual((code, len(vouchers_of(text)[1])), (200, 3))
        self.assertIn("Lakshmi_Textiles", hdr["Content-Disposition"])
        self.assertEqual(self.call(f"/api/v2/export/tally.xml?owner_id={RAMESH}", cookie=meera)[0], 403)
        self.assertEqual(self.call("/api/v2/export/tally.xml")[0], 403)  # not signed in


if __name__ == "__main__":
    unittest.main()
