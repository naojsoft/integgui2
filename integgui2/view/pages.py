#
# E. Jeschke
#
# meta import for all GUI object classes

from .Desktop import *
from .Workspace import *

from .OpePage import *
from .TagPage import *
from .SkPage import *
from .TaskPage import *
from .CodePage import *
from .DirectoryPage import *
from .QueuePage import *
from .InfPage import *
from .EphemPage import *
from .TSCTrackPage import *
from .CopyTSCTrackPage import *
from .HandsetPage import *
try:
    from .TerminalPage import *
except (ImportError, ValueError):
    # Vte 2.91 (GTK3) is not installed; the terminal page is unavailable
    TerminalPage = None
from .FrameInfoPage import *
from .LauncherPage import *
from .ObsInfoPage import *
from .WorkspacePage import *
from .SkMonitorPage import *
#from FitsViewerPage import *
from .LogPage import *
from .DialogPage import *
from .StatMonPage import *
from .OptionsPage import *

#END
