"""Render a guarded source-camera proof using exact visible-node inputs."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import joined02_review as review
from render_slots import acquire,release

if __name__=='__main__':
    review.DEST=review.q.OUT/'joined02-v2-camera-culled'
    review.VIEW_REPORT=review.q.OUT/'joined02-camera-input-v2/report.json'
    acquire(slots=2)
    try:review.main()
    finally:release()
