"""Analytic checks for exact projected surface separation."""
import unittest
import numpy as np
from cart_panel_exact_ray_contact import maximum_gap,BASIS

class ProjectedContactTest(unittest.TestCase):
 def test_parallel_surfaces(self):
  a=np.array([[0,0,0],[4,0,0],[2,4,0]],float);b=a.copy();b[:,2]=2;faces=np.array([[0,1,2]])
  self.assertAlmostEqual(maximum_gap(a@BASIS,faces,b@BASIS,faces)['maximum_receiver_minus_panel_depth'],2)
 def test_maximum_at_crossing_edges_without_contained_vertices(self):
  a=np.array([[0,0,0],[4,0,0],[2,4,0]],float);b=np.array([[-1,2,0],[5,2,6],[2,-1,3]],float);faces=np.array([[0,1,2]])
  # Projected right edges intersect at(11/3,2/3); the upper plane is depth=x+1.
  self.assertAlmostEqual(maximum_gap(a@BASIS,faces,b@BASIS,faces)['maximum_receiver_minus_panel_depth'],14/3)
if __name__=='__main__':unittest.main()
