import importlib.util
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import windows_actions as actions


def catalog(*apps):
    return SimpleNamespace(stdout=json.dumps([{"Name": name, "AppID": ident} for name, ident in apps]))


@unittest.skipUnless(sys.platform == "win32" and importlib.util.find_spec("pythoncom"), "Windows shell bindings")
class NativeAppDiscoveryTests(unittest.TestCase):
    def test_reads_windows_app_names_without_starting_powershell(self):
        apps = [SimpleNamespace(Name="Sketch Blue", Path="Contoso.Sketch!blue")]
        with patch("win32com.client.dynamic.Dispatch") as shell, \
             patch.object(actions.subprocess, "run", side_effect=AssertionError("unexpected PowerShell discovery")):
            shell.return_value.NameSpace.return_value.Items.return_value = apps
            self.assertEqual(actions._read_windows_apps(), [{"Name": "Sketch Blue", "AppID": "Contoso.Sketch!blue"}])

    def test_reuses_an_apartment_owned_by_the_caller(self):
        import pythoncom
        import winerror

        changed = pythoncom.com_error(winerror.RPC_E_CHANGED_MODE, "Already initialized", None, None)
        with patch.object(pythoncom, "CoInitializeEx", side_effect=changed), \
             patch.object(pythoncom, "CoUninitialize") as release, \
             patch("win32com.client.dynamic.Dispatch") as shell, \
             patch.object(actions.subprocess, "run", side_effect=AssertionError("unexpected PowerShell discovery")):
            shell.return_value.NameSpace.return_value.Items.return_value = [SimpleNamespace(Name="Sketch", Path="blue")]
            self.assertEqual(actions._read_windows_apps(), [{"Name": "Sketch", "AppID": "blue"}])
            release.assert_not_called()

    def test_unavailable_shell_folder_uses_windows_fallback(self):
        with patch("win32com.client.dynamic.Dispatch") as shell, \
             patch.object(actions.subprocess, "run", return_value=catalog(("Sketch", "blue"))):
            shell.return_value.NameSpace.return_value = None
            self.assertEqual(actions._read_windows_apps(), [{"Name": "Sketch", "AppID": "blue"}])


@unittest.skipUnless(sys.platform == "win32", "Windows Start menu")
class AppDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(actions, "_app_catalog", actions.WindowsAppCatalog()))
        self.enterContext(patch.object(actions, "_native_windows_apps", return_value=None))
        self.discover = self.enterContext(patch.object(actions.subprocess, "run"))
        self.launch = self.enterContext(patch.object(actions.os, "startfile"))

    def test_repeat_lookup_reuses_the_catalog_and_missing_apps_refresh_it(self):
        self.discover.side_effect = [
            catalog(("Desk Demo", "one")),
            catalog(("Desk Demo", "one"), ("New App", "two")),
        ]
        self.assertEqual(actions.open_named_app("Desk Demo"), ("Opened Desk Demo.", False))
        self.assertEqual(actions.open_named_app("desk demo"), ("Opened Desk Demo.", False))
        self.assertEqual(self.discover.call_count, 1)
        self.assertEqual(actions.open_named_app("New App"), ("Opened New App.", False))
        self.assertEqual(self.discover.call_count, 2)
        self.launch.assert_called_with(r"shell:AppsFolder\two")

    def test_changed_launch_id_is_resolved_again_after_a_failed_open(self):
        self.discover.side_effect = [catalog(("Desk Demo", "old")), catalog(("Desk Demo", "new"))]
        actions.open_named_app("Desk Demo")
        self.launch.side_effect = [FileNotFoundError("removed shortcut"), None]
        self.assertEqual(actions.open_named_app("Desk Demo"), ("Opened Desk Demo.", False))
        self.launch.assert_called_with(r"shell:AppsFolder\new")
        self.assertEqual(self.discover.call_count, 2)

    def test_cold_missing_name_and_ambiguous_match_never_launch(self):
        self.discover.return_value = catalog(("Sketch Blue", "blue"), ("Sketch Red", "red"))
        self.assertIn("couldn’t find", actions.open_named_app("Missing")[0])
        self.assertEqual(self.discover.call_count, 1)
        self.assertIn("Which app", actions.open_named_app("sketch")[0])
        self.launch.assert_not_called()
