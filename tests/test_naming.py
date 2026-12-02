import unittest

from universedownloader.naming import (
    filename_from_headers, render_template, safe_join, sanitize_filename,
)


class TestNaming(unittest.TestCase):
    def test_sanitize_strips_path_traversal(self):
        self.assertNotIn("/", sanitize_filename("../../etc/passwd"))
        self.assertNotIn("..", sanitize_filename(".."))
        self.assertEqual(sanitize_filename("a/b/c.txt"), "a_b_c.txt")
        # dua karakter invalid berurutan (':' + '"') -> dua '_'
        self.assertEqual(sanitize_filename('a<b>:c"d/e\\f|g?h*i.txt'), "a_b__c_d_e_f_g_h_i.txt")

    def test_sanitize_empty_and_reserved(self):
        self.assertEqual(sanitize_filename("   "), "download")
        self.assertTrue(sanitize_filename("CON").startswith("CON_") or sanitize_filename("CON") != "CON")

    def test_sanitize_long_name(self):
        name = "x" * 500 + ".txt"
        out = sanitize_filename(name)
        self.assertLessEqual(len(out), 200)
        self.assertTrue(out.endswith(".txt"))

    def test_safe_join_stays_inside(self):
        p = safe_join("/tmp/root", "ok.txt")
        self.assertTrue(str(p).endswith("ok.txt"))
        # traversal disanitasi jadi tetap di dalam
        p2 = safe_join("/tmp/root", "../evil.txt")
        self.assertIn("/tmp/root", str(p2))

    def test_content_disposition(self):
        h = {"content-disposition": 'attachment; filename="report.pdf"'}
        self.assertEqual(filename_from_headers(h, "http://x/abc", "d"), "report.pdf")
        h2 = {"content-disposition": "attachment; filename*=UTF-8''na%C3%AFve.txt"}
        self.assertEqual(filename_from_headers(h2, "http://x/abc", "d"), "naïve.txt")

    def test_template(self):
        out = render_template("{name}-{domain}.{ext}", {"name": "file", "domain": "ex", "ext": "zip"})
        self.assertEqual(out, "file-ex.zip")


if __name__ == "__main__":
    unittest.main()
