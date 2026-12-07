"""inbox/asrlab_baglanti_kur.sh, step 1 key copy (2026-11-25 fix): --asrlab-key may already be
the target file; then the copy is skipped instead of `install` stopping with "same file".
Only the key copy runs (--only-copy-key) and the target is a temporary path (STLC_KEYDST):
no account, no authorized_keys, no network."""
import os
import shutil
import stat
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "inbox", "asrlab_baglanti_kur.sh")
ARGS = ["--inbox-host", "192.0.2.50", "--inbox-port", "22", "--inbox-user", "ifarlab_teslim",
        "--inbox-dir", "/srv/stlc/inbox", "--host-fingerprint", "SHA256:" + "A" * 43]


class KeyCopy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="stlc_baglanti_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dst = os.path.join(self.tmp, "stlc_keys", "asrlab_submit.pub")

    def key(self, name):
        p = os.path.join(self.tmp, name)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "test " + name, "-f", p], check=True)
        return p + ".pub"

    def run_copy(self, key, *extra):
        env = dict(os.environ, STLC_KEYDST=self.dst)
        return subprocess.run(["bash", SCRIPT, "--asrlab-key", key] + ARGS + ["--only-copy-key"] + list(extra),
                              env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)

    def test_key_already_at_the_target_is_not_copied(self):
        os.makedirs(os.path.dirname(self.dst))
        src = self.key("k1")
        shutil.move(src, self.dst)                      # the key was put straight into ~/stlc_keys
        before = open(self.dst, "rb").read()
        p = self.run_copy(self.dst)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn(b"(same file): copy skipped", p.stdout)
        self.assertNotIn(b"are the same file", p.stdout)          # the install error of before the fix
        self.assertEqual(open(self.dst, "rb").read(), before)
        p = self.run_copy(self.dst, "--dry-run")        # the dry run says the same and changes nothing
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn(b"(same file): copy skipped", p.stdout)

    def test_copy_to_a_new_target(self):
        src = self.key("k2")
        p = self.run_copy(src)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(open(self.dst, "rb").read(), open(src, "rb").read())
        self.assertEqual(stat.S_IMODE(os.stat(self.dst).st_mode), 0o644)
        self.assertEqual([n for n in os.listdir(os.path.dirname(self.dst)) if n.startswith(".asrlab_key")], [])
        p = self.run_copy(src)                          # same content, another file: nothing to do
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn(b"already holds the same key", p.stdout)

    def test_another_key_at_the_target_stops(self):
        os.makedirs(os.path.dirname(self.dst))
        shutil.copy(self.key("old"), self.dst)
        before = open(self.dst, "rb").read()
        p = self.run_copy(self.key("new"))
        self.assertEqual(p.returncode, 3, p.stdout)
        self.assertIn(b"STOP", p.stdout)
        self.assertEqual(open(self.dst, "rb").read(), before)

    def test_dry_run_copies_nothing(self):
        p = self.run_copy(self.key("k3"), "--dry-run")
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertFalse(os.path.exists(self.dst))


if __name__ == "__main__":
    unittest.main()
