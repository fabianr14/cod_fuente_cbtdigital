# 1. Fallback base: cargamos todas las vistas antiguas no migradas
from ..views_legacy import *

# 2. Módulos ordenados: Sobreescribirán a las vistas antiguas que tengan el mismo nombre.
from .api import *
from .citizen import *
from .dashboard import *
from .management import *
from .agenda import *
from .docs import *
from .public import *
from .directory import *
from .reports import *
from .routes import *