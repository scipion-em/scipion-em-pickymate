import os

import pyworkflow.utils as pwutils
from pyworkflow.tests import BaseTest

from pickymate import Plugin


class TestInstall(BaseTest):
    def test_pickymate_runs(self):
        """The installed env and activation work: `pickymate --help` exits 0."""
        pwutils.runJob(None, Plugin.getProgram('pickymate'), '--help',
                       env=Plugin.getEnviron())

    def test_tools_on_disk(self):
        """PICKYMATE_HOME is a clone, so the embedding tools are there for later protocols."""
        self.assertTrue(os.path.isfile(Plugin.getHome('tools', 'tomotwin_embed_picks.py')))
