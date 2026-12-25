import unittest
from airmouse_desktop import Gesture, Mouse
def points(pinch, shift=0):
    p=[(320+shift,240)]*21
    p[0]=(320+shift,320);p[9]=(320+shift,220)
    p[5]=(310+shift,230);p[17]=(390+shift,230)
    p[6]=(305+shift,190);p[8]=(300+shift,160)
    p[4]=(300+shift+pinch,160)
    return p
class Gestures(unittest.TestCase):
    def test_double_and_no_duplicate(self):
        g=Gesture()
        events=[]
        for i in range(80):
            r=10 if 10<=i<20 else 60
            events.append(g.update(points(r),640,480,i*.03)[0])
        self.assertEqual(events.count("double"),1)
        self.assertNotIn("down",events)
    def test_single(self):
        g=Gesture()
        events=[g.update(points(10 if 10<=i<20 else 60),640,480,i*.03,True)[0] for i in range(80)]
        self.assertEqual(events.count("click"),1)
    def test_initial_closed_not_click(self):
        g=Gesture()
        events=[g.update(points(10 if i<20 else 60),640,480,i*.03)[0] for i in range(50)]
        self.assertNotIn("double",events)
    def test_drag(self):
        g=Gesture()
        events=[g.update(points(10 if 10<=i<45 else 60,120 if i>=32 else 0),640,480,i*.03)[0] for i in range(65)]
        self.assertEqual(events.count("down"),1)
        self.assertEqual(events.count("up"),1)
        self.assertNotIn("double",events)
    def test_jitter(self):
        g=Gesture()
        coords=[g.update(points(60,(-1)**i*2),640,480,i*.03)[1] for i in range(50)]
        self.assertLess(max(x for x,y in coords)-min(x for x,y in coords),.005)
if __name__=="__main__":
    unittest.main()
