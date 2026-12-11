"""Tes i18n: fallback locale, format aman, parsing env, kunci tak dikenal."""
import os
import unittest
from unittest import mock

from universedownloader.i18n import (
    LOCALES, Translator, available, get_locale, locale_from_env, set_locale,
)


class TestTranslator(unittest.TestCase):
    def test_default_locale_indonesia(self):
        self.assertEqual(Translator().locale, "id")

    def test_kunci_dikenal_diterjemahkan(self):
        self.assertIn("a.zip", Translator("id").t("download.done", name="a.zip"))

    def test_fallback_ke_en_saat_kunci_hilang_di_locale_aktif(self):
        with mock.patch.dict(LOCALES["id"], clear=True):
            out = Translator("id").t("queue.empty")
        self.assertEqual(out, LOCALES["en"]["queue.empty"])
        self.assertNotEqual(out, "queue.empty")

    def test_locale_tidak_dikenal_fallback_ke_en(self):
        self.assertEqual(
            Translator("xx").t("queue.empty"), LOCALES["en"]["queue.empty"]
        )

    def test_kunci_tak_dikenal_mengembalikan_key_mentah(self):
        self.assertEqual(Translator("id").t("tidak.ada"), "tidak.ada")

    def test_format_args(self):
        self.assertEqual(Translator("id").t("count.items", count=3), "3 item")
        self.assertEqual(Translator("en").t("count.items", count=3), "3 items")

    def test_format_arg_kurang_mengembalikan_teks_apa_adanya(self):
        tpl = LOCALES["en"]["download.done"]
        self.assertEqual(Translator("en").t("download.done"), tpl)
        self.assertEqual(Translator("en").t("download.done", salah="x"), tpl)

    def test_format_value_salah_mengembalikan_teks_apa_adanya(self):
        with mock.patch.dict(LOCALES["en"], {"x.bad": "{n:d}"}):
            self.assertEqual(Translator("en").t("x.bad", n="abc"), "{n:d}")


class TestLocaleGlobal(unittest.TestCase):
    def tearDown(self):
        set_locale("id")

    def test_set_get_locale(self):
        set_locale("en")
        self.assertEqual(get_locale(), "en")
        set_locale("id_ID.UTF-8")
        self.assertEqual(get_locale(), "id")

    def test_available(self):
        self.assertIn("id", available())
        self.assertIn("en", available())


class TestLocaleFromEnv(unittest.TestCase):
    @staticmethod
    def _env(**vals):
        return mock.patch.dict(os.environ, vals, clear=True)

    def test_kosong_default_id(self):
        with self._env():
            self.assertEqual(locale_from_env(), "id")

    def test_lang_indonesia(self):
        with self._env(LANG="id_ID.UTF-8"):
            self.assertEqual(locale_from_env(), "id")

    def test_lang_lain_jadi_en(self):
        with self._env(LANG="en_US.UTF-8"):
            self.assertEqual(locale_from_env(), "en")
        with self._env(LANG="fr_FR"):
            self.assertEqual(locale_from_env(), "en")

    def test_usd_lang_menang_atas_lang(self):
        with self._env(USD_LANG="en", LANG="id_ID.UTF-8"):
            self.assertEqual(locale_from_env(), "en")
        with self._env(USD_LANG="id", LANG="en_US.UTF-8"):
            self.assertEqual(locale_from_env(), "id")


class TestLocalesCatalog(unittest.TestCase):
    def test_minimal_25_kunci(self):
        self.assertGreaterEqual(len(LOCALES["id"]), 25)
        self.assertGreaterEqual(len(LOCALES["en"]), 25)

    def test_id_dan_en_berbagi_kunci_sama(self):
        self.assertEqual(set(LOCALES["id"]), set(LOCALES["en"]))


if __name__ == "__main__":
    unittest.main()
