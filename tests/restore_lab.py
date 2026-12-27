# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Recorrido de la CLI en un estado efímero y limpieza del volumen de destino."""

import os
import subprocess
from contextlib import contextmanager

from nexus.docker_resources import docker
from nexus.domain import Action, Status, service_id
from nexus.registry import Registry
from nexus.storage import locked_directory
from nexus.volume import DataVolume


@contextmanager
def restored_copy(test, root, site):
    def command(*args):
        return subprocess.run(
            ["./install.sh", "--backup", *args],
            env={**os.environ, "NEXUS_STATE": str(root)},
            capture_output=True,
            text=True,
            check=True,
            timeout=240,
        ).stdout.strip()

    with locked_directory(root, create=True):
        original = Registry(root, create=False).labs[site].state
    test.assertTrue(original.retained)
    identifier = command("create", site.value).split()[-1]
    test.assertRegex(identifier, "^[a-f0-9]{32}$")
    test.assertIn(identifier, command("list"))
    key = service_id(command("restore", identifier, "Copia local").split()[-1])
    registry = Registry(root, create=False)
    lab = registry.labs[key]
    volume = DataVolume(lab.state.project, registry.entries[key].recipe.data_path)
    try:
        test.assertEqual(registry.labs[site].state, original)
        test.assertNotEqual(lab.state.project, original.project)
        test.assertNotEqual(lab.state.retained, original.retained)
        test.assertTrue(lab.state.retained)
        test.assertFalse(lab.state.installed or lab.state.auto or lab.state.patch_auto)
        test.assertIsNone(lab.run(Action.INSTALL))
        test.assertIs(lab.state.status, Status.HEALTHY)
        yield lab
    finally:
        if lab.state.installed:
            lab.run(Action.REMOVE)
        volume.verify(lab.state.retained, None)
        docker("volume", "rm", volume.name)
