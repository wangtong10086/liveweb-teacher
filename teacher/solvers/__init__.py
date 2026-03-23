"""Template solvers and registry."""

from .arxiv import ArxivTemplateSolver
from .base import GenericStartUrlCanonicalSolver
from .coingecko import CoinGeckoTemplateSolver
from .hackernews import HackerNewsTemplateSolver
from .hybrid import HybridTemplateSolver
from .openmeteo import OpenMeteoTemplateSolver
from .registry import SolverRegistry, build_default_registry
from .stooq import StooqTemplateSolver
from .taostats import TaostatsTemplateSolver

__all__ = [
    "ArxivTemplateSolver",
    "CoinGeckoTemplateSolver",
    "GenericStartUrlCanonicalSolver",
    "HackerNewsTemplateSolver",
    "HybridTemplateSolver",
    "OpenMeteoTemplateSolver",
    "SolverRegistry",
    "StooqTemplateSolver",
    "TaostatsTemplateSolver",
    "build_default_registry",
]
