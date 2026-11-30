"""Valida o formato de exposição do exportador RAPL (não precisa de RAPL)."""
import unittest

from measure.rapl_exporter import format_metrics


class TestExporter(unittest.TestCase):
    def test_sem_rapl(self):
        text = format_metrics(None)
        self.assertIn("rapl_available 0", text)
        self.assertNotIn("rapl_energy_joules_total", text)

    def test_com_rapl(self):
        text = format_metrics({"package": 12.5, "dram": 1.25})
        self.assertIn("rapl_available 1", text)
        self.assertIn('rapl_energy_joules_total{domain="package"} 12.500000', text)
        self.assertIn('rapl_energy_joules_total{domain="dram"} 1.250000', text)
        self.assertTrue(text.endswith("\n"))


if __name__ == "__main__":
    unittest.main()
