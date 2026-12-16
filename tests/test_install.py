import os
from pathlib import Path
import subprocess
import tempfile
import unittest


INSTALL = Path(__file__).resolve().parents[1] / "scripts/install.sh"


class Install(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="setup 'quoted' ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.paths = self.root / "github path"
        self.paths.write_text("/existing/bin\n")
        self.env = dict(os.environ, RUNNER_TEMP=str(self.root), GITHUB_PATH=str(self.paths),
                        RUNNER_OS="Linux", RUNNER_ARCH="X64", PATH=f"{self.root}:{os.environ['PATH']}")

    def curl(self, body):
        fake = self.root / "curl"
        fake.write_text("#!/usr/bin/env bash\nset -eu\n" + body)
        fake.chmod(0o700)

    def install(self):
        return subprocess.run([INSTALL], env=self.env, capture_output=True, text=True, timeout=15)

    def test_tampered_checksums(self):
        """catches: a changed release checksum file being trusted before extraction."""
        self.curl('while [[ $1 != --output ]]; do shift; done\nprintf "tampered\\n" > "$2"\n')
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SHA256SUMS verification failed", result.stderr)
        self.assertEqual(self.paths.read_text(), "/existing/bin\n")


if __name__ == "__main__":
    unittest.main()
