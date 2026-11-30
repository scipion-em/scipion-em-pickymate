import os

import pwem
import pyworkflow.utils as pwutils

from .constants import *

__version__ = '0.1.0'
_references = []


class Plugin(pwem.Plugin):
    _homeVar = PICKYMATE_HOME
    _pathVars = [PICKYMATE_HOME]
    _supportedVersions = [PICKYMATE_VERSION]
    _url = "https://github.com/scipion-em/scipion-em-pickymate"

    @classmethod
    def _defineVariables(cls):
        # Dev override: point both at your own clone and env in scipion.conf.
        cls._defineEmVar(PICKYMATE_HOME, PICKYMATE_ENV_NAME)
        cls._defineVar(PICKYMATE_ENV_ACTIVATION, f'conda activate {PICKYMATE_ENV_NAME}')

    @classmethod
    def getEnviron(cls):
        environ = pwutils.Environ(os.environ)
        environ.pop('PYTHONPATH', None)  # Scipion's PYTHONPATH would leak into PickyMate's env
        return environ

    @classmethod
    def getActivationCmd(cls):
        return f'{cls.getCondaActivationCmd()} {cls.getVar(PICKYMATE_ENV_ACTIVATION)}'

    @classmethod
    def getProgram(cls, program):
        return f'{cls.getActivationCmd()} && {program}'

    @classmethod
    def defineBinaries(cls, env):
        # void.tgz: Scipion creates software/em/pickymate-<ver> empty and runs this inside it.
        # The app comes from PyPI; tools/ (the TomoTwin embedding script) and tutorial/ (test
        # data) are not in that package, so they come from the same release's GitHub archive.
        top = f'PickyMate-{PICKYMATE_VERSION}'
        cmd = (f"{cls.getCondaActivationCmd()} "
               f"conda create -y -n {PICKYMATE_ENV_NAME} python=3.12 pip && "
               f"conda activate {PICKYMATE_ENV_NAME} && "
               f"pip install pickymate=={PICKYMATE_VERSION} && "
               f"wget -qO- {PICKYMATE_URL}/archive/refs/tags/v{PICKYMATE_VERSION}.tar.gz | "
               f"tar xz --strip-components=1 {top}/tools {top}/tutorial && "
               f"touch pickymate_installed")
        env.addPackage('pickymate', version=PICKYMATE_VERSION,
                       tar='void.tgz',
                       commands=[(cmd, 'pickymate_installed')],
                       neededProgs=['wget'] + ([] if cls.getCondaActivationCmd() else ['conda']),
                       default=True,
                       vars={'PATH': os.environ.get('PATH', '')})  # keep conda on PATH
