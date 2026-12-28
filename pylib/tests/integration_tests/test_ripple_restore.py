# SPDX-License-Identifier: GPL-2.0-or-later

import configparser
from contextlib import contextmanager
import logging
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from openrazer._fake_driver import FakeDevice
from openrazer_daemon.daemon import RazerDaemon
from openrazer_daemon.dbus_services.service import DBusService
from openrazer_daemon.hardware.keyboards import RazerBlackWidowChroma


class RippleRestoreTest(unittest.TestCase):
    SERIAL = 'XX0000000203'

    def setUp(self):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        driver = FakeDevice('razerblackwidowchroma', serial=self.SERIAL, tmp_dir=temporary_directory.name)
        self.addCleanup(driver.close)
        self.device_path = next(Path(temporary_directory.name).iterdir())
        self.persistence_file = Path(temporary_directory.name) / 'persistence.conf'

    @contextmanager
    def open_keyboard(self, restore_persistence):
        config = configparser.ConfigParser()
        config['Startup'] = {'restore_persistence': str(restore_persistence), 'persistence_dual_boot_quirk': 'False'}
        persistence = configparser.ConfigParser()
        persistence.status = {'changed': False}
        persistence.read(self.persistence_file)

        with patch.object(DBusService, '__init__', return_value=None):
            keyboard = RazerBlackWidowChroma(
                str(self.device_path), 0, config, persistence, testing=True,
                additional_interfaces=None, additional_methods=[], unknown_serial_counter={},
            )
        try:
            yield keyboard
        finally:
            keyboard.close()

    def save_persistence(self, keyboard):
        daemon = SimpleNamespace(
            _razer_devices=[SimpleNamespace(dbus=keyboard)],
            _persistence=keyboard.persistence,
            logger=logging.getLogger(__name__),
        )
        RazerDaemon.write_persistence(daemon, self.persistence_file)

    def test_restores_ripple_after_custom_effect_and_restart(self):
        for colour, refresh_rate in [((140, 70, 35), 0.067), (None, 0.083)]:
            with self.subTest(colour=colour):
                with self.open_keyboard(False) as keyboard:
                    if colour is None:
                        keyboard.setRippleRandomColour(refresh_rate)
                    else:
                        keyboard.setRipple(*colour, refresh_rate)

                    thread = keyboard.ripple_manager._ripple_thread
                    keyboard.setCustom()
                    self.assertFalse(thread.active)
                    keyboard.restoreLastEffect()
                    self.assertTrue(thread.active)
                    self.assertEqual(thread._colour, colour)
                    self.assertEqual(thread._refresh_rate, refresh_rate)
                    self.save_persistence(keyboard)

                with self.open_keyboard(False) as keyboard:
                    self.assertFalse(keyboard.ripple_manager._ripple_thread.active)

                with self.open_keyboard(True) as keyboard:
                    thread = keyboard.ripple_manager._ripple_thread
                    self.assertTrue(thread.active)
                    self.assertEqual(thread._colour, colour)
                    self.assertEqual(thread._refresh_rate, refresh_rate)

    def test_restores_old_ripple_setting_at_default_refresh_rate(self):
        persistence = configparser.ConfigParser()
        persistence[self.SERIAL] = {'backlight_effect': 'rippleRandomColour'}
        with self.persistence_file.open('w') as stream:
            persistence.write(stream)

        with self.open_keyboard(True) as keyboard:
            thread = keyboard.ripple_manager._ripple_thread
            self.assertTrue(thread.active)
            self.assertEqual(thread._refresh_rate, 0.040)
