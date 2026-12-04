"""The list model behind the tables: whatever rows it gets, the changes it tells the view must
turn the old list into the new one (the view only knows what it was told)."""
import random
import unittest
import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning, module="gi.events")
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
from stargazer.widgets import KeyedModel  # noqa: E402


class KeyedModelTests(unittest.TestCase):
    def check(self, model, steps):
        seen = []           # what the view would have, from the changes alone

        def changed(m, position, removed, added):
            seen[position:position + removed] = [m.get_item(i).data for i in range(position, position + added)]

        model.connect("items-changed", changed)
        for rows in steps:
            model.set_rows(rows)
            self.assertEqual(seen, rows)
            self.assertEqual([model.get_item(i).data for i in range(model.get_n_items())], rows)

    def test_random_changes(self):
        rng = random.Random(7)
        steps = []
        rows = []
        for _ in range(300):
            rows = [r for r in rows if rng.random() > 0.15]
            for _ in range(rng.randrange(4)):
                rows.insert(rng.randrange(len(rows) + 1), rng.randrange(60))
            rows = list(dict.fromkeys(rows))            # keys are unique in a list
            if rng.random() < 0.2:
                rng.shuffle(rows)
            steps.append(list(rows))
        self.check(KeyedModel(lambda r: r), steps)

    def test_big_change_replaced_in_one_go(self):
        model = KeyedModel(lambda r: r)
        model.DIFF_LIMIT = 10
        self.check(model, [list(range(50)), list(range(100, 160)), [1, 2] + list(range(100, 160)), []])

    def test_items_follow_their_rows(self):
        model = KeyedModel(lambda r: r[0])
        model.set_rows([("a", 1), ("b", 1)])
        item = model.get_item(1)
        model.set_rows([("c", 1), ("a", 2), ("b", 2)])
        self.assertIs(model.get_item(2), item)              # the same list item, new data
        self.assertEqual(item.data, ("b", 2))


if __name__ == "__main__":
    unittest.main()
