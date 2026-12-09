"""Tests for chdman_core. Run from the repo root:

    python3 -m unittest discover tests
"""
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import chdman_core as core  # noqa: E402

# Test paths are written with "/"; this gives the platform's own form.
P = os.path.normpath


class ResolveCommandTest(unittest.TestCase):
    def test_cue_is_always_cd(self):
        for mode in core.DISC_MODES:
            self.assertEqual(core.resolve_command("/x/Game.cue", mode), "createcd")

    def test_iso_follows_mode(self):
        self.assertEqual(core.resolve_command("/x/Game.ISO", "auto"), "createdvd")
        self.assertEqual(core.resolve_command("/x/Game.iso", "dvd"), "createdvd")
        self.assertEqual(core.resolve_command("/x/Game.iso", "cd"), "createcd")


class OutputPathTest(unittest.TestCase):
    def test_beside_source(self):
        self.assertEqual(core.output_path(P("/a/b/Game (USA).cue")), P("/a/b/Game (USA).chd"))

    def test_custom_folder(self):
        self.assertEqual(core.output_path(P("/a/b/Game.iso"), P("/out")), P("/out/Game.chd"))


class ProgressTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(core.parse_progress("Compressing, 82.1% complete... (ratio=45.0%)  "),
                         ("Compressing", 82.1))
        self.assertEqual(core.parse_progress("Verifying, 3% complete..."), ("Verifying", 3.0))
        self.assertIsNone(core.parse_progress("Compression complete ... final ratio = 45.0%"))

    def test_iter_output_splits_carriage_returns(self):
        data = (b"Output CHD:   x.chd\nCompressing, 0.0% complete...  \r"
                b"Compressing, 50.0% complete...  \rCompression complete\r\nlast")
        self.assertEqual(list(core.iter_output(io.BytesIO(data))), [
            "Output CHD:   x.chd",
            "Compressing, 0.0% complete...  ",
            "Compressing, 50.0% complete...  ",
            "Compression complete",
            "last",
        ])


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, data=b""):
        path = os.path.join(self.dir, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_source_files_lists_tracks_then_cue(self):
        cue = self.write("Game.cue", b'FILE "Game (Track 1).bin" BINARY\n'
                                     b"  TRACK 01 MODE2/2352\n"
                                     b"FILE Track2.bin BINARY\n")
        self.assertEqual(core.source_files(cue), [
            os.path.join(self.dir, "Game (Track 1).bin"),
            os.path.join(self.dir, "Track2.bin"),
            cue,
        ])

    def test_source_files_iso(self):
        self.assertEqual(core.source_files("/x/a.iso"), ["/x/a.iso"])

    def test_collect_disc_images(self):
        a = self.write("b/Second.ISO")
        b = self.write("a/First.cue")
        self.write("a/First.bin")
        self.write("a/.hidden.cue")
        loose = self.write("Loose.iso")
        found = core.collect_disc_images([self.dir, os.path.join(self.dir, "notes.txt")])
        self.assertEqual(found, [loose, b, a])

    def test_hash_file(self):
        path = self.write("x.bin", b"hello world")
        seen = []
        h = core.hash_file(path, on_bytes=seen.append)
        self.assertEqual(h["size"], 11)
        self.assertEqual(h["crc32"], "0d4a1185")
        self.assertEqual(h["md5"], "5eb63bbbe01eeed093cb22bb8f5acdc3")
        self.assertEqual(h["sha1"], "2aae6c35c94fcfb415dbe95f408b9ce91ee846ed")
        self.assertEqual(sum(seen), 11)

    def test_hash_file_cancel(self):
        path = self.write("x.bin", b"data")
        with self.assertRaises(core.Cancelled):
            core.hash_file(path, cancelled=lambda: True)


class PlaylistTest(unittest.TestCase):
    def test_disc_info(self):
        self.assertEqual(core.disc_info("/x/Game (USA) (Disc 2).cue"), ("Game (USA)", 2))
        self.assertEqual(core.disc_info("/x/Game (Europe) (Disc 1) (Rev 1).chd"),
                         ("Game (Europe) (Rev 1)", 1))
        self.assertEqual(core.disc_info("Game [CD3].iso"), ("Game", 3))
        self.assertEqual(core.disc_info("Game (disk 1 of 3).cue"), ("Game", 1))
        self.assertIsNone(core.disc_info("/x/Game (USA).cue"))
        self.assertIsNone(core.disc_info("/x/Discworld (USA).cue"))
        self.assertIsNone(core.disc_info("/x/(Disc 1).cue"))

    def test_groups_in_disc_order(self):
        groups = core.m3u_groups([
            P("/out/Game (USA) (Disc 2).chd"),
            P("/out/Game (USA) (Disc 10).chd"),
            P("/out/Game (USA) (Disc 1).chd"),
            P("/out/Single (USA).chd"),
        ])
        self.assertEqual(groups, {P("/out/Game (USA).m3u"): [
            P("/out/Game (USA) (Disc 1).chd"),
            P("/out/Game (USA) (Disc 2).chd"),
            P("/out/Game (USA) (Disc 10).chd"),
        ]})

    def test_needs_two_discs_in_one_folder(self):
        self.assertEqual(core.m3u_groups([P("/out/Game (Disc 1).chd")]), {})
        self.assertEqual(core.m3u_groups([P("/a/Game (Disc 1).chd"), P("/b/Game (Disc 2).chd")]), {})

    def test_regions_stay_separate(self):
        groups = core.m3u_groups([P("/o/G (USA) (Disc 1).chd"), P("/o/G (USA) (Disc 2).chd"),
                                  P("/o/G (Japan) (Disc 1).chd")])
        self.assertEqual(list(groups), [P("/o/G (USA).m3u")])

    def test_text_is_relative(self):
        self.assertEqual(core.m3u_text(P("/o/G.m3u"), [P("/o/G (Disc 1).chd"), P("/o/G (Disc 2).chd")]),
                         "G (Disc 1).chd\nG (Disc 2).chd\n")

    def test_per_disc_folders(self):
        d1 = P("/roms/MGS (USA) (Disc 1) (v1.0)/MGS (USA) (Disc 1) (v1.0).chd")
        d2 = P("/roms/MGS (USA) (Disc 2) (v1.0)/MGS (USA) (Disc 2) (v1.0).chd")
        groups = core.m3u_groups([d2, d1])
        self.assertEqual(groups, {P("/roms/MGS (USA) (v1.0).m3u"): [d1, d2]})
        self.assertEqual(core.m3u_text(P("/roms/MGS (USA) (v1.0).m3u"), groups[P("/roms/MGS (USA) (v1.0).m3u")]),
                         "MGS (USA) (Disc 1) (v1.0)/MGS (USA) (Disc 1) (v1.0).chd\n"
                         "MGS (USA) (Disc 2) (v1.0)/MGS (USA) (Disc 2) (v1.0).chd\n")

    def test_unrelated_folders_not_grouped(self):
        # Folders that aren't named after their disc don't count as per-disc folders.
        self.assertEqual(core.m3u_groups([P("/roms/a/G (Disc 1).chd"), P("/roms/b/G (Disc 2).chd")]), {})


class ChdmanLookupTest(unittest.TestCase):
    def tearDown(self):
        core.set_chosen_chdman(None)

    def test_chosen_chdman_comes_first(self):
        with tempfile.TemporaryDirectory() as d:
            exe = os.path.join(d, "chdman.exe" if core.IS_WINDOWS else "chdman")
            with open(exe, "w") as f:
                f.write("")
            os.chmod(exe, 0o755)
            core.set_chosen_chdman(exe)
            self.assertEqual(core.find_chdman(), exe)

    def test_missing_chosen_chdman_is_ignored(self):
        core.set_chosen_chdman("/nonexistent/chdman")
        self.assertNotEqual(core.find_chdman(), "/nonexistent/chdman")


class WindowsTest(unittest.TestCase):
    """The Windows branches, checked on any platform."""
    def windows(self):
        return mock.patch.multiple(core, IS_MAC=False, IS_LINUX=False, IS_WINDOWS=True)

    def test_install_instructions(self):
        with self.windows():
            command, note = core.install_instructions()
        self.assertEqual(command, "winget install MAMEdev.MAME")
        self.assertIn("Locate chdman", note)

    def test_settings_in_appdata(self):
        with self.windows(), mock.patch.dict(os.environ, {"APPDATA": "/appdata"}):
            self.assertEqual(core.settings_path(),
                             os.path.join("/appdata", "CHDMAN", "settings.json"))

    def test_mame_folders_searched(self):
        env = {"ProgramFiles": "/pf", "LOCALAPPDATA": "/local"}
        with mock.patch.dict(os.environ, env, clear=True):
            dirs = core._windows_dirs()
        self.assertIn("C:\\MAME", dirs)
        self.assertIn(os.path.join("/pf", "MAME"), dirs)
        self.assertIn(os.path.join("/local", "Programs", "MAME"), dirs)


class DistroTest(unittest.TestCase):
    def detect(self, text):
        with tempfile.NamedTemporaryFile("w", suffix="os-release", delete=False) as f:
            f.write(text)
        try:
            return core.linux_distro(f.name)
        finally:
            os.remove(f.name)

    def test_families(self):
        self.assertEqual(self.detect('ID=ubuntu\nID_LIKE=debian\n'), "debian")
        self.assertEqual(self.detect('ID=linuxmint\nID_LIKE="ubuntu debian"\n'), "debian")
        self.assertEqual(self.detect('ID=fedora\n'), "fedora")
        self.assertEqual(self.detect('ID=nobara\nID_LIKE="rhel centos fedora"\n'), "fedora")
        self.assertEqual(self.detect('ID=arch\n'), "arch")
        self.assertEqual(self.detect('ID=endeavouros\nID_LIKE=arch\n'), "arch")
        self.assertIsNone(self.detect('ID=opensuse-tumbleweed\nID_LIKE="opensuse suse"\n'))

    def test_missing_file(self):
        self.assertIsNone(core.linux_distro("/nonexistent/os-release"))


if __name__ == "__main__":
    unittest.main()
