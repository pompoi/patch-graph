"""Who speaks for an owner: the owner, their team, or the steward.

The directory of people and teams is loaded from outside. Nobody edits it through
the door, since anyone who could mark an owner as gone could take over their objects.
"""

from dataclasses import dataclass

from .records import is_owner, is_person, is_team


@dataclass(frozen=True)
class Person:
    teams: frozenset[str] = frozenset()  # for someone who has left, the teams they were on
    left: bool = False


@dataclass(frozen=True)
class Directory:
    people: dict[str, Person]
    steward: str | None = None  # a person or a team; speaks only when nobody else can

    @classmethod
    def parse(cls, raw):
        """Read {"steward": id, "people": {id: {"teams": [id], "left": bool}}}, or raise ValueError."""
        if not isinstance(raw, dict):
            raise ValueError("a directory must be an object with people and steward")
        for key in raw.keys() - {"people", "steward"}:
            raise ValueError(f"unknown key {key!r}")
        if not isinstance(raw.get("people"), dict):
            raise ValueError("people must be an object with one entry per person")
        directory = cls({id: _person(id, entry) for id, entry in raw["people"].items()}, raw.get("steward"))
        steward = directory.steward
        if steward is not None and not (is_owner(steward) and directory._knows(steward)):
            raise ValueError(f"steward must be a person or team in the directory, not {steward!r}")
        return directory

    def speakers(self, owner):
        """The people who can say yes for an owner. Empty when nobody can."""
        if is_person(owner) and self._here(owner):
            return {owner}
        members = set().union(*map(self._members, self._teams(owner)))
        return members or self._here(self.steward)

    def gone(self, id):
        """Why a person or team cannot act or own anything new, or None when they can."""
        if not self._knows(id):
            return f"{id} is not in the directory"
        if self._here(id):
            return None
        return f"{id} has left" if is_person(id) else f"{id} has no members left"

    def standing(self, by, owner):
        """In what role someone speaks for an owner, or None when they are the owner or do not."""
        if by == owner or by not in self.speakers(owner):
            return None
        gone = self.gone(owner)
        team = next((team for team in sorted(self._teams(owner)) if by in self._members(team)), None)
        return (f"as a member of {team}" if team else "as the steward") + (f", because {gone}" if gone else "")

    def _knows(self, id):
        return id in self.people or any(id in person.teams for person in self.people.values())

    def _here(self, id):
        """The people behind an ID who have not left."""
        if id in self.people:
            return set() if self.people[id].left else {id}
        return self._members(id)

    def _members(self, team):
        return {id for id, person in self.people.items() if team in person.teams and not person.left}

    def _teams(self, owner):
        return {owner} if is_team(owner) else self.people.get(owner, Person()).teams


class _Everyone:
    """No directory: every person is here and speaks for themselves, and teams are unknown."""

    def speakers(self, owner):
        return {owner} if is_person(owner) else set()

    def gone(self, id):
        return None if is_person(id) else f"{id} is a team, and no directory says who is on it"

    def standing(self, by, owner):
        return None


EVERYONE = _Everyone()


def _person(id, entry):
    if not is_person(id):
        raise ValueError(f"{id!r} is not a person: ID")
    if not isinstance(entry, dict):
        raise ValueError(f"{id} must be an object with teams and left")
    for key in entry.keys() - {"teams", "left"}:
        raise ValueError(f"{id}: unknown key {key!r}")
    teams, left = entry.get("teams", []), entry.get("left", False)
    if not isinstance(teams, list) or not all(map(is_team, teams)):
        raise ValueError(f"{id}: teams must be a list of team: IDs")
    if not isinstance(left, bool):
        raise ValueError(f"{id}: left must be true or false")
    return Person(frozenset(teams), left)
