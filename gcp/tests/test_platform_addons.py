import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from common import ConfigError
from fixtures import HANDOFF
from platform_addons import eso_values
from test_service import fixture


ESO_IMAGE_DIGEST = '7881e1d92c771428f4f180f607b7418515a577094f911fd72cd8740f0234450e'


def release(version='2.10.0'):
    registry = HANDOFF['artifact_registry']['mirror']
    return {'externalSecrets': {
        'version': version,
        'image': f'{registry}/external-secrets@sha256:{ESO_IMAGE_DIGEST}',
    }}


class PlatformAddonsTests(unittest.TestCase):
    def test_verified_eso_release_pins_all_three_images(self):
        try:
            values = eso_values(fixture(), release())
        except ConfigError as exc:
            self.fail(f'verified ESO 2.10.0 was rejected: {exc}')
        expected = {
            'repository': HANDOFF['artifact_registry']['mirror'] + '/external-secrets',
            'tag': f'v2.10.0@sha256:{ESO_IMAGE_DIGEST}',
            'flavour': '',
        }

        self.assertEqual(values['image'], expected)
        self.assertEqual(values['webhook']['image'], expected)
        self.assertEqual(values['certController']['image'], expected)

    def test_previous_eso_release_is_rejected(self):
        with self.assertRaises(ConfigError):
            eso_values(fixture(), release('2.1.0'))


if __name__ == '__main__':
    unittest.main()
