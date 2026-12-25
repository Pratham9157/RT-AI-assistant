"""Tests for the notes and reminders RT keeps. They use a temporary file and a pretend clock."""

from datetime import datetime, timedelta

import pytest

from rt.notebook import MAX_NOTES, MAX_REMINDERS, Notebook

SATURDAY = datetime(2026, 12, 26, 9, 0)
MINUTE, DAY = timedelta(minutes=1), timedelta(days=1)


class World:
    """A notebook with a clock that the test sets."""

    def __init__(self, folder):
        """Start on a Saturday morning with an empty notebook."""
        self.now, self.file, self.changes = SATURDAY, folder / "RT" / "notebook.json", 0
        self.open()

    def open(self):
        """Open the notebook, as RT does when it starts."""
        self.book = Notebook(self.file, now=lambda: self.now)
        self.book.on_change = self.changed

    def changed(self):
        """Count the changes that the window would hear about."""
        self.changes += 1


@pytest.fixture
def world(tmp_path):
    """Give each test its own notebook."""
    return World(tmp_path)


def test_notes_survive_a_restart(world):
    """Notes in every script come back, as one line each, and a repeated one is kept once."""
    for text in ("મારી બહેનનું નામ મીરા છે", "मुझे चाय पसंद है", " I park \n on level 3 ", "I park on level 3"):
        world.book.remember(text)
    world.open()
    expected = ["મારી બહેનનું નામ મીરા છે", "मुझे चाय पसंद है", "I park on level 3"]
    assert [note.text for note in world.book.notes] == expected
    assert world.changes == 3


def test_a_note_can_be_forgotten_once(world):
    """The window can ask twice, for example after two quick clicks."""
    note = world.book.remember("The code is on the fridge")
    assert world.book.forget(note.id)
    assert not world.book.forget(note.id)
    world.open()
    assert world.book.notes == []


def test_the_notebook_cannot_grow_forever(world):
    """Each request takes the notes along, so there is a limit."""
    for number in range(MAX_NOTES):
        world.book.remember(f"Note {number}")
    with pytest.raises(ValueError, match="Forget one first"):
        world.book.remember("One more")
    with pytest.raises(ValueError):  # Too long.
        Notebook(world.file.with_name("other.json")).remember("x" * 201)
    for number in range(MAX_REMINDERS):
        world.book.remind(f"Reminder {number}", SATURDAY + DAY)
    with pytest.raises(ValueError, match="Remove one first"):
        world.book.remind("One more", SATURDAY + DAY)


def test_a_reminder_rings_once(world):
    """It rings when its time comes, and stays until the user puts it away."""
    reminder = world.book.remind("Call Meera", SATURDAY + 10 * MINUTE)
    assert world.book.ring() == []
    world.now += 10 * MINUTE
    assert [each.text for each in world.book.ring()] == ["Call Meera"]
    assert world.book.ring() == []
    world.open()
    assert [each.rang for each in world.book.reminders] == [True]
    assert world.book.remove(reminder.id)
    assert world.book.reminders == []


def test_a_reminder_missed_while_rt_was_closed_rings_later(world):
    """RT may be closed, or the PC asleep, at the chosen time."""
    world.book.remind("Take the medicine", SATURDAY + MINUTE)
    world.now += 3 * DAY
    world.open()
    assert [each.at for each in world.book.ring()] == [SATURDAY + MINUTE]


def test_a_time_in_the_past_is_refused(world):
    """The AI can work out a date wrongly. The message tells it the present time."""
    with pytest.raises(ValueError, match="Saturday 26 December 2026, 09:00"):
        world.book.remind("Too late", SATURDAY)


def test_snoozing_only_works_after_ringing(world):
    """Ten minutes later it rings again."""
    reminder = world.book.remind("Tea", SATURDAY + MINUTE)
    assert not world.book.snooze(reminder.id)
    world.now += MINUTE
    world.book.ring()
    assert world.book.snooze(reminder.id)
    world.now += 9 * MINUTE
    assert world.book.ring() == []
    world.now += MINUTE
    assert len(world.book.ring()) == 1


@pytest.mark.parametrize(
    ("repeat", "days"),
    # From Saturday 26 December. Every weekday starts on Monday, and skips the next weekend.
    [("daily", [26, 27, 28]), ("weekly", [26, 33, 40]), ("weekdays", [28, 29, 30, 31, 32, 35])],
)
def test_repeating_reminders(world, repeat, days):
    """Each kind rings on the right days, at the same time of day."""
    world.book.remind("Stretch", SATURDAY + MINUTE, repeat)
    rang = []
    while len(rang) < len(days):
        world.now += timedelta(hours=1)
        rang += [each.at for each in world.book.ring()]
    first_day = datetime(2026, 12, 1, 9, 1)
    assert rang == [first_day + (day - 1) * DAY for day in days]


def test_an_ignored_daily_reminder_does_not_pile_up(world):
    """After a week of not looking there is one to put away, and the daily one goes on."""
    world.book.remind("Water the plants", SATURDAY + MINUTE, "daily")
    for _ in range(7):
        world.now += DAY
        assert len(world.book.ring()) == 1
    assert [(each.rang, each.repeat) for each in world.book.reminders] == [(True, "never"), (False, "daily")]


def test_a_week_without_rt_rings_once(world):
    """Seven missed days are one thing to know, not seven."""
    world.book.remind("Water the plants", SATURDAY + MINUTE, "daily")
    world.now += 7 * DAY
    assert len(world.book.ring()) == 1
    assert world.book.ring() == []


@pytest.mark.parametrize("damage", [b'{"notes": [{"id": 1', "મીરા".encode("utf-16")])
def test_a_damaged_file_does_not_stop_rt(world, damage):
    """RT starts empty, and the damaged file is kept. Also if an editor saved it in another encoding."""
    world.book.remember("Something")
    world.file.write_bytes(damage)
    world.open()
    assert world.book.notes == []
    assert world.file.with_suffix(".broken.json").exists()


def test_a_time_with_a_zone_counts_as_damaged(world):
    """Somebody may edit the file. Such a time cannot be compared, and would stop every request."""
    reminder = '{"id": "1", "text": "Tea", "at": "2026-12-27T08:30:00Z"}'
    world.file.parent.mkdir()
    world.file.write_text(f'{{"reminders": [{reminder}]}}', encoding="utf-8")
    world.open()
    assert world.book.reminders == [] and world.book.ring() == []


def test_a_full_disk(world, monkeypatch):
    """What cannot be saved is not promised, but a reminder still rings."""
    world.book.remind("Leave now", SATURDAY + MINUTE)

    def full(*args, **options):
        """Act as Windows without free space."""
        raise OSError("No space left")

    monkeypatch.setattr("pathlib.Path.write_text", full)
    with pytest.raises(OSError):
        world.book.remember("This is lost")
    assert world.book.notes == []
    world.now += MINUTE
    assert len(world.book.ring()) == 1
    assert world.book.ring() == []
