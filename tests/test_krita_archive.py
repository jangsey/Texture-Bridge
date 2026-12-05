"""Test the read-only KRA fast path without launching Krita or using user assets."""

import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile


source = Path(__file__).resolve().parents[1] / "krita_bridge.py"
spec = importlib.util.spec_from_file_location("texture_bridge_archive", source)
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class KritaArchiveTest(unittest.TestCase):
    def test_hidden_guide_prefers_saved_projection(self):
        marker = "Synthetic UV"
        xml = (
            '<DOC><IMAGE><layers>'
            '<layer name="Synthetic UV" nodetype="paintlayer" visible="0"/>'
            "</layers></IMAGE></DOC>"
        )
        projection = b"synthetic projection payload"
        with tempfile.TemporaryDirectory(prefix="texture-bridge-test-") as temporary:
            project = Path(temporary) / "fixture.kra"
            result = Path(temporary) / "result.png"
            with zipfile.ZipFile(project, "w") as archive:
                archive.writestr("maindoc.xml", xml)
                archive.writestr("mergedimage.png", projection)
            before = project.read_bytes()
            self.assertEqual(bridge.export(project, result, marker)["method"], "KRA 合成图")
            self.assertEqual(result.read_bytes(), projection)
            self.assertEqual(project.read_bytes(), before)

    def test_duplicate_guide_is_not_accepted(self):
        with tempfile.TemporaryDirectory(prefix="texture-bridge-test-") as temporary:
            project = Path(temporary) / "fixture.kra"
            with zipfile.ZipFile(project, "w") as archive:
                archive.writestr(
                    "maindoc.xml",
                    '<DOC><IMAGE><layers><layer name="UV"/><layer name="UV"/></layers></IMAGE></DOC>',
                )
            with zipfile.ZipFile(project) as archive, self.assertRaises(RuntimeError):
                bridge.layer_metadata(archive, "UV")


if __name__ == "__main__":
    unittest.main()
