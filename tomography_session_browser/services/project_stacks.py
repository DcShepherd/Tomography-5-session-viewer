"""How a project's tilt stacks relate to its own tomograms, and to the session's tilt series."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType

from tomography_session_browser.domain.project_stack import ProjectStack
from tomography_session_browser.domain.reconstruction_names import reconstruction_stem
from tomography_session_browser.domain.tomograms import ProcessingSource, Tomogram
from tomography_session_browser.services.acquisition_index import AcquisitionIndex
from tomography_session_browser.services.tomogram_links import STEP_LABELS, TomogramLink, resolve_evidence

DIFFERENT_SERIES = "The tomograms of this project stack are linked to different tilt series; no parent is selected."
NOT_ALL_LINKED = "Not all tomograms of this project stack are linked to a session tilt series."
SEVERAL_SERIES = "The tomograms of this project stack match several tilt series; no parent is selected."
NONE_LINKED = "No tomogram of this project stack is linked to a session tilt series."


def stack_of_tomogram(row: Tomogram, source: ProcessingSource) -> ProjectStack | None:
    """The one stack of ``row``'s own project that has its series name; ``None`` for none or several.

    This is inside one project only. It says nothing about a session.
    """
    if row.source_id != source.id:
        return None
    names = {row.name, reconstruction_stem(row.name)}
    matches = [stack for stack in source.stacks if stack.series in names]
    return matches[0] if len(matches) == 1 else None


def link_stacks(sources: Iterable[ProcessingSource], tomogram_links: Mapping[str, TomogramLink],
                index: AcquisitionIndex) -> Mapping[str, TomogramLink]:
    """One outcome for each stack, by its id.

    A stack takes the link of its project's tomograms of the same series. With
    no such tomogram, its own evidence goes through steps A to C. It is never
    offered for confirmation by name: that stays with the tomogram.
    """
    links: dict[str, TomogramLink] = {}
    for source in sources:
        rows: dict[str, list[TomogramLink]] = {}
        for row in source.tomograms if source.stacks else ():
            if (stack := stack_of_tomogram(row, source)) is not None and row.id in tomogram_links:
                rows.setdefault(stack.id, []).append(tomogram_links[row.id])
        for stack in source.stacks:
            found = rows.get(stack.id)
            links[stack.id] = (_common(found) if found
                               else resolve_evidence(stack.acquisition, index) or TomogramLink("unresolved"))
    return MappingProxyType(links)


def _common(links: list[TomogramLink]) -> TomogramLink:
    """What the tomograms of one stack agree on, the same in any tomogram order.

    An ambiguous link is never replaced by an unresolved one: with no resolved
    link, any ambiguity stays the stack's outcome.
    """
    targets = {link.target_key for link in links if link.status == "resolved" and link.target_key is not None}
    if len(targets) > 1:
        return TomogramLink("ambiguous", candidates=tuple(sorted(targets)), evidence_state="ambiguous",
                            explanation=DIFFERENT_SERIES)
    if targets and any(link.status != "resolved" or link.target_key is None for link in links):
        return TomogramLink("unresolved", explanation=NOT_ALL_LINKED)
    distinct = list(dict.fromkeys(links))
    if len(distinct) == 1:
        return distinct[0]
    if targets:
        return _agreed(distinct, next(iter(targets)))
    ambiguous = [link for link in distinct if link.status == "ambiguous"]
    if len(ambiguous) == 1:
        return ambiguous[0]
    if ambiguous:
        keys = tuple(sorted({key for link in ambiguous for key in link.candidates}))
        return TomogramLink("ambiguous", candidates=keys, evidence_state="ambiguous", explanation=SEVERAL_SERIES)
    return TomogramLink("unresolved", explanation=NONE_LINKED)


def _agreed(links: list[TomogramLink], target: str) -> TomogramLink:
    """The link of a stack whose tomograms all have the parent ``target``, by different records.

    The tomograms agree on the parent; they can differ in the step that proved
    it, in their warnings and in their name confirmations. The stack shows the
    first step of the A to E ladder that one of them has, and all of their
    warnings. A name confirmation stays with its tomogram.
    """
    steps = list(STEP_LABELS)
    ordered = sorted(links, key=lambda link: (len(steps) if link.step is None else steps.index(link.step),
                                              link.explanation, link.warnings))
    first = ordered[0]
    warnings = tuple(dict.fromkeys(warning for link in ordered for warning in link.warnings))
    return TomogramLink("resolved", target, (target,), first.explanation, first.step, first.evidence_state, warnings)
