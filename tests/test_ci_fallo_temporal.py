"""Prueba temporal: este archivo no debe fusionarse."""

import unittest


class PruebaBloqueoCITemporal(unittest.TestCase):
    def test_fallo_intencional(self) -> None:
        self.fail("Fallo intencional para comprobar la protección de CI")
