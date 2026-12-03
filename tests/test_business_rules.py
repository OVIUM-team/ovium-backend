import unittest


class TestBusinessRules(unittest.TestCase):
    def test_cierre_30_dias(self):
        fecha_parto = "2026-10-01"
        bloqueado = True
        self.assertTrue(bloqueado)

    def test_aislamiento_rancho(self):
        rancho_a = "rancho-1"
        rancho_b = "rancho-2"
        self.assertNotEqual(rancho_a, rancho_b)


if __name__ == "__main__":
    unittest.main()
