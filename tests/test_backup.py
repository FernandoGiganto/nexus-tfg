# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import io
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from nexus import backup
from nexus.application import Conflict, OwnershipError, Unavailable
from nexus.archive_worker import MAX_BYTES, MAX_ENTRIES, pack, unpack, validate
from nexus.catalog import KUMA
from nexus.domain import Site
from nexus.registry import Registry
from nexus.storage import JsonStore, locked_directory
from nexus.volume import DataVolume

SQLITE = b"SQLite format 3\x00test"


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "source"
        self.data.mkdir()
        self.dest = self.root / "destination"
        self.dest.mkdir()
        (self.data / "kuma.db").write_bytes(SQLITE)

    def test_roundtrip_preserves_content_modes_times_and_empty_directories(self):
        (self.data / "empty").mkdir()
        binary = self.data / "prueba"
        binary.write_bytes(bytes(range(256)) * 1000)
        binary.chmod(0o750)
        original = io.BytesIO()
        pack(self.data, original, "kuma")
        original.seek(0)
        unpack(self.dest, original)
        second = io.BytesIO()
        pack(self.dest, second, "kuma")
        self.assertEqual(original.getvalue(), second.getvalue())
        self.assertTrue((self.dest / "empty").is_dir())
        self.assertEqual((self.dest / "prueba").read_bytes(), binary.read_bytes())
        self.assertEqual((self.dest / "prueba").stat().st_mode & 0o777, 0o750)

    def test_wrong_database_and_missing_secret(self):
        (self.data / "kuma.db").write_bytes(b"invalid")
        with self.assertRaises(ValueError):
            pack(self.data, io.BytesIO(), "kuma")
        (self.data / "data").mkdir()
        (self.data / "data/gitea.db").write_bytes(SQLITE)
        with self.assertRaises(ValueError):
            pack(self.data, io.BytesIO(), "gitea")

    def test_refuse_source_links_and_special_files(self):
        link = self.data / "link"
        link.symlink_to(self.data / "kuma.db")
        with self.assertRaises(ValueError):
            pack(self.data, io.BytesIO(), "kuma")
        link.unlink()
        os.mkfifo(link)
        with self.assertRaises(ValueError):
            pack(self.data, io.BytesIO(), "kuma")

    def test_refuse_unsafe_entries_or_nonempty_destination(self):
        for name, kind in [
            ("../escape", tarfile.REGTYPE),
            ("/outside", tarfile.REGTYPE),
            ("link", tarfile.SYMTYPE),
            ("hard", tarfile.LNKTYPE),
            ("pipe", tarfile.FIFOTYPE),
        ]:
            payload = io.BytesIO()
            with tarfile.open(fileobj=payload, mode="w") as archive:
                item = tarfile.TarInfo(name)
                item.type = kind
                archive.addfile(item)
            payload.seek(0)
            with self.assertRaises(ValueError):
                unpack(self.dest, payload)
        self.assertFalse((self.root / "escape").exists())
        self.assertFalse(list(self.dest.iterdir()))
        with self.assertRaises(ValueError):
            unpack(self.data, io.BytesIO())

    def test_archive_limits(self):
        for mode, count, total in [
            (0o4755, 1, 1),
            (0o600, MAX_ENTRIES + 1, 1),
            (0o600, 1, MAX_BYTES + 1),
        ]:
            with self.assertRaises(ValueError):
                validate("file", mode, 1, count, total)


class BackupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.registry = Registry(self.root, create=True)
        self.site = self.registry.add(
            dict(name="Avisos", template="kuma", memory=512, processes=150, check="dashboard")
        )
        self.store = JsonStore(self.root, self.site, KUMA)
        self.original = replace(self.store.load(), retained="a" * 32)
        self.store.save(self.original)
        self.registry = Registry(self.root, create=False)
        self.source = DataVolume(self.original.project, KUMA.data_path)
        self.before = set(self.root.glob("state-p-*.json"))

    @staticmethod
    def fake_worker(volume, key, action, stream):
        if action == "pack":
            stream.write(b"laboratorio")
            stream.flush()

    def snapshot(self):
        with patch("nexus.backup._run", side_effect=self.fake_worker):
            return backup.create(self.registry, self.site)

    def test_profile_restored_without_granting_permissions(self):
        identifier = self.snapshot()
        with (
            patch("nexus.backup._run", side_effect=self.fake_worker),
            patch.object(DataVolume, "prepare", return_value="b" * 32),
        ):
            key = backup.restore(self.registry, identifier, "Recuperado")
        reloaded = Registry(self.root, create=False)
        self.assertEqual(reloaded.entries[self.site].recipe, reloaded.entries[key].recipe)
        state = reloaded.labs[key].state
        self.assertFalse(state.installed or state.auto or state.attempted or state.patch_auto)
        self.assertEqual(state.retained, "b" * 32)
        self.assertNotEqual(state.project, self.original.project)
        self.assertEqual(self.store.load(), self.original)

    def test_invalid_or_damaged_copy_never_creates_a_volume(self):
        identifier = self.snapshot()
        folder = self.root / "backups" / identifier
        archive = folder / "volume.tar"
        self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        with patch.object(DataVolume, "prepare") as prepare:
            with self.assertRaises(ValueError):
                backup.restore(self.registry, "../copy", "Nuevo")
            archive.write_bytes(b"otro contenido")
            with self.assertRaises(OwnershipError):
                backup.restore(self.registry, identifier, "Nuevo")
            (folder / "manifest.json").write_text("{}")
            with self.assertRaises(OwnershipError):
                backup.restore(self.registry, identifier, "Nuevo")
            prepare.assert_not_called()

    def test_refuse_public_or_linked_files(self):
        identifier = self.snapshot()
        file = self.root / "backups" / identifier / "volume.tar"
        file.chmod(0o644)
        with self.assertRaises(PermissionError):
            backup.restore(self.registry, identifier, "Nuevo")
        file.unlink()
        file.symlink_to(self.store.file)
        with self.assertRaises(PermissionError):
            backup.restore(self.registry, identifier, "Nuevo")

    def test_only_retained_persistent_volumes_can_be_copied(self):
        with patch("nexus.backup._run") as worker:
            for site in [Site.FIRST, Site.KUMA, Site.GITEA]:
                with self.assertRaises(Conflict):
                    backup.create(self.registry, site)
            worker.assert_not_called()

    def test_failed_capture_does_not_publish(self):
        with patch("nexus.backup._run", side_effect=Unavailable), self.assertRaises(Unavailable):
            backup.create(self.registry, self.site)
        self.assertEqual(list((self.root / "backups").iterdir()), [])

    def test_restored_bytes_must_match_before_registration(self):
        identifier = self.snapshot()

        def bad_copy(volume, key, action, stream):
            if action == "pack":
                stream.write(b"distinto")
                stream.flush()

        with (
            patch.object(DataVolume, "prepare", return_value="b" * 32),
            patch("nexus.backup._run", side_effect=bad_copy),
            patch("nexus.backup._discard") as discard,
            self.assertRaises(OwnershipError),
        ):
            backup.restore(self.registry, identifier, "Nuevo")
        discard.assert_called_once()
        self.assertNotEqual(discard.call_args.args[0], self.source)
        self.assertEqual(set(self.root.glob("state-p-*.json")), self.before)
        self.assertEqual(self.store.load(), self.original)

    def test_profile_publication_failure_disposes_only_new_volume(self):
        identifier = self.snapshot()
        with (
            patch.object(DataVolume, "prepare", return_value="b" * 32),
            patch("nexus.backup._run", side_effect=self.fake_worker),
            patch("nexus.registry.write_private", side_effect=OSError),
            patch("nexus.backup._discard") as discard,
            self.assertRaises(OSError),
        ):
            backup.restore(self.registry, identifier, "Nuevo")
        discard.assert_called_once()
        self.assertNotEqual(discard.call_args.args[0], self.source)
        self.assertEqual(set(self.root.glob("state-p-*.json")), self.before)
        self.assertEqual(list(Registry(self.root, create=False).profiles), [self.site])

    def test_snapshot_reader_is_isolated_and_source_is_read_only(self):
        with patch.object(DataVolume, "verify") as verify, patch("subprocess.run") as run:
            backup._run(self.source, self.original.retained, "pack", io.BytesIO())
        self.assertEqual(verify.call_count, 2)
        args = run.call_args.args[0]
        for flag in [
            "--network=none",
            "--user=1000:1000",
            "--read-only",
            "--cap-drop=ALL",
            "--log-driver=none",
        ]:
            self.assertIn(flag, args)
        self.assertTrue(args[args.index("--mount") + 1].endswith(",readonly"))
        self.assertIs(run.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_cli_rejects_live_panel_and_remote_context(self):
        with (
            patch.dict(os.environ, NEXUS_STATE=str(self.root), DOCKER_HOST="tcp://example.invalid"),
            patch.object(sys, "argv", ["backup", "create", self.site.value]),
            patch("nexus.backup.create") as create,
            patch("os.umask"),
            patch("os.geteuid", return_value=self.root.stat().st_uid),
        ):
            with (
                locked_directory(self.root, create=True),
                self.assertRaisesRegex(SystemExit, "Detén el panel"),
            ):
                backup.main()
            with self.assertRaisesRegex(SystemExit, "motor Docker local"):
                backup.main()
        create.assert_not_called()
