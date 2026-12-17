# study-skills

Agent Skills that turn a course folder into a topic map, teach and quiz the learner topic by topic, and track progress in tiers.

## Topics and their kind

**Topic**:
A coherent section of course material, with an ID, title, sources and testable concepts, listed in `study/topics.md`.
_Avoid_: Lesson, section

**Kind**:
Whether a topic is core or supplementary. A property of a topic (and, as a default for new topics, of a content folder); unrelated to a folder's role.
_Avoid_: Type, category, role

**Core topic**:
A topic every learner is expected to learn; the default kind. Only core topics count toward progress and are offered or quizzed without being asked for.
_Avoid_: Required topic, main topic

**Supplementary topic**:
An optional deep-dive topic that stays out of default teaching, quizzing, exams and progress counts until the learner names it.
_Avoid_: Optional topic, extra, bonus, trimmed

**Supplementary folder**:
A content folder marked supplementary in the course config, whose topics are tagged supplementary when every source comes from such folders.
_Avoid_: Optional folder

## Scope

**Scope**:
The topics a command works on, chosen from tokens that are paths, topic IDs or loose names; an empty scope means the whole course's core topics.

**Naming a topic**:
A scope token names a supplementary topic when it is that topic's ID, or when it matches that topic and no core topic.
_Avoid_: Selecting, including

## Content folders

**Role**:
What a content folder contributes: topics (`material`), question style (`style-reference`), or both.
_Avoid_: Kind, type
