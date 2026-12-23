import unittest
from pathlib import Path
import sys
import importlib.util
import tempfile
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from decision import Observation, first_decisions, outcome, UNKNOWN
from record_trials import cue


def observations(labels):
    return [Observation(i, i*.2, (i+1)*.1, label) for i,label in enumerate(labels)]


def load_analysis():
    path = Path(__file__).resolve().parents[1]/"4_analyze.py"
    spec = importlib.util.spec_from_file_location("analysis", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class DecisionTests(unittest.TestCase):
    def test_three_rules(self):
        d = first_decisions(observations(["A"]*5))
        self.assertEqual([d[n].frame_index for n in (1,3,5)], [0,2,4])
        self.assertEqual(d[1].video_s, 0)
        self.assertGreater(d[1].elapsed_s, 0)

    def test_identity_change_and_wrong_early(self):
        d = first_decisions(observations(["B", "A", "A", "A", "A", "A"]))
        self.assertEqual([outcome("A",d[n]) for n in (1,3,5)], ["wrong","correct","correct"])

    def test_missing_and_multiple_break_streak(self):
        d = first_decisions(observations([UNKNOWN,UNKNOWN,None,UNKNOWN,UNKNOWN,UNKNOWN]))
        self.assertEqual(d[3].frame_index, 5)
        self.assertIsNone(d[5])

    def test_index_gap_breaks_streak(self):
        d = first_decisions([Observation(i,i*.2,i*.1,"A") for i in (0,1,3,4)])
        self.assertIsNone(d[3])

    def test_unknown_vs_no_face(self):
        d = first_decisions(observations([None]*5))
        self.assertEqual(outcome(UNKNOWN,d[1]),"no_decision")
        d = first_decisions(observations([UNKNOWN]*5))
        self.assertEqual(outcome(UNKNOWN,d[5]),"correct")

    def test_guidance(self):
        self.assertEqual(cue("expression",0,6),"Senyum alami")
        self.assertEqual(cue("expression",2,6),"Kembali netral")
        self.assertEqual(cue("rotation",4,6),"Tahan sedikit menoleh kanan")

    def test_recording_automatic_without_keypress(self):
        import types
        import record_trials as recording
        import numpy as np
        clock = [0.0]
        frames = []

        class Camera:
            def read(self):
                clock[0] += .04
                return True, np.zeros((48,64,3), dtype=np.uint8)
            def release(self): pass

        class Writer:
            def __init__(self, path, *args):
                Path(path).touch()
            def isOpened(self): return True
            def write(self, frame): frames.append(frame.copy())
            def release(self): pass

        fake = types.SimpleNamespace(VideoWriter=Writer, VideoWriter_fourcc=lambda *a: 0,
                                     imshow=lambda *a: None, waitKey=lambda *a: -1,
                                     destroyAllWindows=lambda: None, rectangle=lambda *a: None)
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, {"cv2":fake}), \
             patch.object(recording,"VIDEOS",Path(folder)), patch.object(recording,"open_camera",lambda cfg:Camera()), \
             patch.object(recording,"panel",lambda frame,*a:frame.fill(255)), \
             patch.object(recording.time,"perf_counter",lambda:clock[0]):
            video, stamps, count = recording.record_clip("K01","frontal","test",{"experiment":{"fps":5,"duration_s":6}})
            self.assertTrue(video.exists())
            self.assertEqual(count,30)
            self.assertEqual(len(recording.read_csv(stamps)),30)
            self.assertTrue(all(not frame.any() for frame in frames))

    def test_summary_denominator_and_ack(self):
        rows=[]
        for n in (1,3,5):
            for t,group,exp,category in [("T1","known","A","correct"),("T2","unknown",UNKNOWN,"no_decision")]:
                rows.append(dict(trial_id=t,rule_frames=n,group=group,expected_label=exp,outcome=category,
                                 decision_time_s="0.2" if category=="correct" else "", video_confirmation_s="0" if category=="correct" else "",mqtt_status="ack" if category=="correct" else "no_decision",rtt_ms="15" if category=="correct" else ""))
        result=load_analysis().summarize(rows)
        self.assertEqual(result[0]["accuracy_pct"],50)
        self.assertEqual(result[0]["no_decision"],1)
        self.assertEqual(result[0]["mqtt_attempted"],1)
        self.assertEqual(result[0]["median_rtt_ms"],15)
        with self.assertRaises(ValueError):
            load_analysis().summarize(rows[:-1])


if __name__ == "__main__":
    unittest.main()
