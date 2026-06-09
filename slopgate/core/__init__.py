"""Shared supply-chain admission primitives.

Extracted from the package (slopsquatting) gate so a future model-hub gate can
reuse the parts that are genuinely source-agnostic — name-distance detection,
the finding/verdict model, and the report emitters.

Deliberately NOT shared: intake (how you enumerate subjects) and decision logic
(which signals mean block/warn). Those differ enough between a package registry
and a model hub that forcing them through one pipeline would be premature
abstraction. Each adapter owns its own intake and its own evaluate().
"""
