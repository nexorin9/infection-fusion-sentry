"""
pytest configuration for infection-fusion-sentry
"""
import sys
from pathlib import Path

# Add project root to sys.path so that 'src' can be imported as a package
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
