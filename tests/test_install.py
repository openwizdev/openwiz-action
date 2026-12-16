import json
import os
import shutil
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
                        OPENWIZ_RUN="", RUNNER_OS="Linux", RUNNER_ARCH="X64", PATH=f"{self.root}:{os.environ['PATH']}")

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

    def test_missing_path(self):
        """catches: downloading when the runner cannot receive the PATH entry."""
        self.paths.unlink()
        self.curl('touch "$RUNNER_TEMP/called"')
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing GITHUB_PATH", result.stderr)
        self.assertFalse((self.root / "called").exists())

    def test_unsupported_runner(self):
        """catches: selecting an unrelated build or downloading for an unknown runner."""
        self.env["RUNNER_ARCH"] = "unknown"
        self.curl('touch "$RUNNER_TEMP/called"')
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsupported runner", result.stderr)
        self.assertFalse((self.root / "called").exists())

    def test_path_injection(self):
        """catches: a runner path adding a second directory to PATH."""
        for suffix in ("\nextra", ":extra", "\rextra"):
            folder = self.root / suffix
            folder.mkdir()
            self.env["RUNNER_TEMP"] = str(folder)
            result = self.install()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("invalid runner temp", result.stderr)
            self.assertEqual(self.paths.read_text(), "/existing/bin\n")


@unittest.skipUnless("EXPECTED_TARGET" in os.environ, "run after the native action step")
class Native(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cache 'quoted' ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        target = os.environ["EXPECTED_TARGET"]
        cache_name = "setup-openwiz-0.1.3-" + target
        self.seed = Path(os.environ["RUNNER_TEMP"]) / cache_name
        self.cache = self.root / cache_name
        self.archive = f"openwiz-0.1.3-{target}.tar.gz"
        self.paths = self.root / "github path"
        self.paths.write_text("/existing/bin\n")
        self.env = dict(os.environ, RUNNER_TEMP=str(self.root), GITHUB_PATH=str(self.paths),
                        PATH=f"{self.root}:{os.environ['PATH']}", SEED=str(self.seed))
        self.fake = self.root / "curl"
        self.fake.write_text("#!/bin/sh\ntouch \"$RUNNER_TEMP/network\"\nexit 9\n")
        self.fake.chmod(0o700)

    def install(self, command=""):
        return subprocess.run([INSTALL], env=dict(self.env, OPENWIZ_RUN=command),
                              capture_output=True, text=True, timeout=20)

    def test_native(self):
        """catches: wrong target, missing runtime or PATH only set inside the action."""
        binary = Path(shutil.which("openwiz"))
        identity = (binary.parent / "runtime/openwiz-build.txt").read_text().splitlines()
        self.assertEqual(identity[1], "0.1.3")
        self.assertEqual(identity[3], os.environ["EXPECTED_TARGET"])
        output = subprocess.check_output(["openwiz", "help", "--agent"], timeout=15)
        self.assertEqual(json.loads(output)["schema"], "openwiz.cli.v1")

    def test_offline(self):
        """catches: network access on a warm cache or reuse of a modified executable."""
        shutil.copytree(self.seed, self.cache)
        first = self.install()
        self.assertEqual(first.returncode, 0, first.stderr)
        binary = Path(self.paths.read_text().splitlines()[-1]) / "openwiz"
        binary.write_bytes(b"damaged")
        second = self.install('openwiz "help" --agent')
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(json.loads(second.stdout)["schema"], "openwiz.cli.v1")
        self.assertFalse((self.root / "network").exists())
        self.assertEqual(binary.read_bytes(), b"damaged")
        self.assertEqual(len(self.paths.read_text().splitlines()), 3)

    def test_bad_cache(self):
        """catches: modified or ambiguous cached bytes reaching PATH before verification."""
        shutil.copytree(self.seed, self.cache)
        sums = self.cache / "SHA256SUMS"
        original = sums.read_bytes()
        sums.write_bytes(original + original)
        self.assertIn("SHA256SUMS verification failed", self.install().stderr)
        sums.write_bytes(original)
        archive = self.cache / self.archive
        archive.write_bytes(b"partial")
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(self.archive + " verification failed", result.stderr)
        archive.unlink()
        self.assertIn("incomplete cache", self.install().stderr)
        self.assertEqual(self.paths.read_text(), "/existing/bin\n")
        self.assertFalse((self.root / "network").exists())

    def test_cache_link(self):
        """catches: following an existing cache link outside the install directory."""
        self.cache.symlink_to(self.seed, target_is_directory=True)
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid cache directory", result.stderr)
        self.assertEqual(self.paths.read_text(), "/existing/bin\n")
        self.assertFalse((self.root / "network").exists())

    def test_extraction(self):
        """catches: publishing a partial runtime after a failed or empty extraction."""
        shutil.copytree(self.seed, self.cache)
        tar = self.root / "tar"
        for status in (1, 0):
            tar.write_text(f"#!/bin/sh\nexit {status}\n")
            tar.chmod(0o700)
            result = self.install()
            self.assertNotEqual(result.returncode, 0)
            if status == 0:
                self.assertIn("incomplete release", result.stderr)
            self.assertEqual(self.paths.read_text(), "/existing/bin\n")
        tar.unlink()
        self.assertEqual(self.install().returncode, 0)

    def test_retry(self):
        """catches: partial downloads becoming cache hits or overwriting unrelated data."""
        neighbor = self.root / "saved"
        neighbor.write_text("keep")
        self.fake.write_text("""#!/usr/bin/env bash
set -eu
[[ $1 == -q && $* == *" --connect-timeout 10 --max-time 60 --output "* ]] || exit 90
while [[ $1 != --output ]]; do shift; done
[[ $# == 3 ]] || exit 91
echo "$3" >> "$RUNNER_TEMP/requests"
name=${3##*/}
if [[ $name != SHA256SUMS && -n ${FAULT:-} ]]; then
  printf 'partial' > "$2"
  if [[ $FAULT == signal ]]; then kill -TERM "$PPID"; fi
  exit 28
fi
cp "$SEED/$name" "$2"
""")
        for fault in ("timeout", "signal"):
            self.env["FAULT"] = fault
            result = self.install()
            self.assertEqual(result.returncode, 28 if fault == "timeout" else 143, result.stderr)
            self.assertFalse(self.cache.exists())
            self.assertEqual(self.paths.read_text(), "/existing/bin\n")
        del self.env["FAULT"]
        result = self.install("openwiz --help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Usage:", result.stdout)
        self.assertEqual((self.cache / self.archive).read_bytes(), (self.seed / self.archive).read_bytes())
        self.assertEqual(neighbor.read_text(), "keep")
        url = "https://github.com/openwizdev/OpenWiz/releases/download/v0.1.3/"
        self.assertEqual((self.root / "requests").read_text().splitlines(),
                         [url + "SHA256SUMS", url + self.archive] * 3)

    def test_command(self):
        """catches: shell evaluation, split input, or swallowing the CLI exit status."""
        shutil.copytree(self.seed, self.cache)
        marker = self.root / "injected"
        for bad in ("openwiz '", "echo wrong", "openwiz --help\nopenwiz --help"):
            self.assertNotEqual(self.install(bad).returncode, 0)
        result = self.install('openwiz "bad command" $(touch "$RUNNER_TEMP/injected")')
        self.assertFalse(marker.exists())
        self.assertIn("bad command", result.stderr)
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
