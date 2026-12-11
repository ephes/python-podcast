"""Exercise app deployment entry points without running an infrastructure tool."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class DeployRecipeTests(unittest.TestCase):
    def test_dispatch(self):
        real_just = shutil.which("just")
        if real_just is None:
            self.skipTest("just is required for deployment recipe invocation tests")
        repo = Path(__file__).resolve().parents[1]
        for host in ("production", "staging"):
            for override_root in (False, True):
                with self.subTest(host=host, override_root=override_root), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    control = root / "ops control"
                    control.mkdir()
                    bin_dir = root / "bin"
                    bin_dir.mkdir()
                    recorder = bin_dir / "just"
                    recorder.write_text(
                        "#!/usr/bin/env python3\n"
                        "import json, os, pathlib, sys\n"
                        "pathlib.Path(os.environ['RECORD']).write_text(json.dumps({"
                        "'args':sys.argv[1:], 'cwd':os.getcwd(), "
                        "'env':{k:os.environ.get(k) for k in "
                        "['PROJECTS_ROOT','SOPS_AGE_KEY_FILE']}}))\n"
                        "sys.exit(int(os.environ.get('DISPATCH_EXIT', '0')))\n"
                    )
                    recorder.chmod(0o755)
                    env = os.environ.copy()
                    env.pop("PROJECTS_ROOT", None)
                    env.update(
                        PATH=str(bin_dir) + os.pathsep + env["PATH"],
                        OPS_CONTROL=str(control),
                        SOPS_AGE_KEY_FILE=str(root / "age key"),
                        RECORD=str(root / "record.json"),
                    )
                    expected_root = repo.parent
                    if override_root:
                        expected_root = root / "selected sources"
                        env["PROJECTS_ROOT"] = str(expected_root)
                    for exit_code in (0, 23):
                        env["DISPATCH_EXIT"] = str(exit_code)
                        (root / "record.json").unlink(missing_ok=True)
                        result = subprocess.run(
                            [real_just, "--justfile", str(repo / "justfile"), f"deploy-{host}"],
                            cwd=root,
                            env=env,
                            capture_output=True,
                            text=True,
                        )
                        self.assertEqual(result.returncode == 0, exit_code == 0, result.stderr)
                        record = json.loads((root / "record.json").read_text())
                        self.assertEqual(record["args"], ["deploy-one", "python_podcast", host])
                        self.assertEqual(record["cwd"], str(control.resolve()))
                        self.assertEqual(record["env"]["PROJECTS_ROOT"], str(expected_root))
                        self.assertEqual(record["env"]["SOPS_AGE_KEY_FILE"], env["SOPS_AGE_KEY_FILE"])

    def test_no_ansible_bootstrap_recipe(self):
        # ops-control deploys python_podcast through pyinfra and no longer has the
        # Ansible collections the removed deploy-bootstrap recipe installed.
        real_just = shutil.which("just")
        if real_just is None:
            self.skipTest("just is required for deployment recipe invocation tests")
        repo = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [real_just, "--justfile", str(repo / "justfile"), "--summary"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
        )
        recipes = result.stdout.split()
        self.assertIn("deploy-staging", recipes)
        self.assertNotIn("deploy-bootstrap", recipes)
        justfile = (repo / "justfile").read_text()
        for retired in ("OPS_LIBRARY_PATH", "ansible-galaxy", "ANSIBLE_GALAXY_CMD"):
            self.assertNotIn(retired, justfile)


class SmokeRecipeTests(unittest.TestCase):
    """``just smoke`` probes the site names, never the SSH host names."""

    PATHS = ["/show/", "/show/feed/podcast/mp3/rss.xml", "/accounts/login/", "/robots.txt", "/sitemap.xml"]

    def run_smoke(self, host, failing_url=None):
        real_just = shutil.which("just")
        if real_just is None:
            self.skipTest("just is required for the smoke recipe tests")
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            curl = bin_dir / "curl"
            curl.write_text(
                "#!/usr/bin/env python3\n"
                "import os, sys\n"
                "if sys.argv[1] != '-q': sys.exit(99)  # ~/.curlrc must not apply\n"
                "url = sys.argv[-1]\n"
                "with open(os.environ['RECORD'], 'a') as fh: fh.write(url + '\\n')\n"
                "sys.stdout.write('503' if url == os.environ.get('FAILING_URL') else '200')\n"
            )
            curl.chmod(0o755)
            record = root / "urls"
            record.touch()
            env = os.environ.copy()
            env.update(PATH=str(bin_dir) + os.pathsep + env["PATH"], RECORD=str(record))
            if failing_url:
                env["FAILING_URL"] = failing_url
            result = subprocess.run(
                [real_just, "--justfile", str(repo / "justfile"), "smoke", host],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
            )
            return result, record.read_text().split()

    def test_site_names(self):
        sites = {
            "staging": "https://python-podcast.staging.django-cast.com",
            "production": "https://python-podcast.de",
        }
        for host, base in sites.items():
            with self.subTest(host=host):
                result, urls = self.run_smoke(host)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(urls, [base + path for path in self.PATHS])
                self.assertNotIn("wersdoerfer.de", result.stdout)

    def test_failing_page(self):
        url = "https://python-podcast.staging.django-cast.com/robots.txt"
        result, urls = self.run_smoke("staging", failing_url=url)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f"503 {url}", result.stdout)
        # Every page is still checked after a failure.
        self.assertEqual(len(urls), len(self.PATHS))

    def test_unknown_host(self):
        result, urls = self.run_smoke("staging.wersdoerfer.de")
        self.assertEqual(result.returncode, 2)
        self.assertIn("host must be staging or production", result.stderr)
        self.assertEqual(urls, [])


if __name__ == "__main__":
    unittest.main()
