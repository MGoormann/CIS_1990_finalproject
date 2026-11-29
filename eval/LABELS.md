# How the expected answers (labels) were made

Cases are in `eval/cases.csv`. Every case has one expected recommendation:
`recognize`, `partial`, `reject` or `not_enough_information`.

## Real cases (`label_type = real`)

The label is the decision that was actually made for an RWTH student (from experience
reports or from students who reported it). The source is in the `label_source` column.

## Constructed cases (`label_type = constructed`)

The cases were chosen and labelled by the student (Willi) from the official course texts.
There was no real decision for them. The labels follow this rule:

- **recognize**: the Penn course covers the RWTH module, and no important RWTH topic is
  missing at Penn.
- **partial**: there is a clear overlap, but **an important RWTH topic is missing at Penn**.
- **reject**: the two courses are about different subjects (no real overlap).

Whether a missing topic is "important" is the student's judgment. It is written in the
`notes` column for every recognize and partial case.

## Changes to labels

- 2026-11-29, before any test run: the rule above was written down and the constructed
  test cases were checked against it. case25 (location and layout planning missing at Penn)
  and case26 (energy methods and buckling missing at Penn) were changed from recognize to
  partial. case27 (regression not mentioned at Penn) and case30 (grippers missing at Penn)
  stayed recognize: the student judged those topics as not important.
- 2026-11-29: case21 (real) confirmed as recognize for Wirtschaftsingenieurwesen
  Maschinenbau. The note's "rejected for a Maschinenbau student" refers to a student in a
  different program.
