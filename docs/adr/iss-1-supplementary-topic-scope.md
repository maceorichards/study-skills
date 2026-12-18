# Supplementary topics: stored per topic, and named only by unambiguous scope tokens

A topic's kind (core or supplementary) is stored on the topic in `study/topics.md`, not derived from `study/config.md` at runtime. Setup tags new topics from supplementary folders, but the stored line wins: it keeps hand edits, and it survives folders being moved or reflagged.

Supplementary topics stay out of default teaching, quizzing, mock exams and progress counts unless the scope names them. A topic ID always names its topic. A path or loose name names a supplementary topic only when it matches no core topic. A token that matches both kinds keeps only the core topics and prints a note listing the supplementary ones it left out. So `/quiz-me week03` never pulls in a deep-dive by accident, and `/quiz-me supplementary/` or the deep-dive's ID does.

## Considered Options

- Any matching token includes supplementary topics: simplest, but broad tokens such as a week folder would quietly bring deep-dives back into the core path.
- Only IDs and paths count, never loose names: predictable, but it breaks the "name it by title" habit the skills already teach.
