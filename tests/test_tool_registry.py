import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from infrastructure.tools import specs

class T(unittest.TestCase):
    def test_specs(self):
        names={x["name"] for x in specs()}
        self.assertTrue({"weather","where","map","near","route"} <= names)
        for x in specs():
            self.assertTrue(x["description"])
            self.assertEqual(len(x["stages"]),2)
if __name__=="__main__": unittest.main()
