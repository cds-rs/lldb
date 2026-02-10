CHANGES.txt

0.1.1 (2026-01-18)
------------------

### Testing DSL

- Add Free Monad test DSL with do-notation (`@test`, `yield Cmd(...)`, `yield Check(...)`)
- Support multiple runners from the same test definition: MockRunner (fast, deterministic),
  LLDBRunner (real execution), ScriptGenerator (.lldb files), DryRunner (structure validation)
- Add tagged command system (`.tag("name")`) for mock response matching
- Add `.map(parser)` for inline output parsing within test pipelines

### Test Coverage

- Complete DSL tests for all core type commands: rvec, rstring, rstr, rslice, rbox, rstruct
- Add cross-reference tests verifying pointers appear in raw memory reads
- Add equivalence tests confirming ptr/len/cap match raw LLDB expression evaluation
- Add unit tests for Result monad and helper functions

### Normalization Layer

- Add output normalization for equivalence testing (addresses, whitespace, type names)
- Normalize platform-specific type representations (e.g., `unsigned int` vs `u32`)
  so tests pass across toolchain versions

### Parsers

- Add structured output parsers for rvec, rstring, rstr, rslice, rbox, rstruct, rinspect, rvars
- Parsers return typed dataclasses for clean assertions in tests

### Other

- Clarify rinspect only handles known types (falls back to rstruct for unknowns)
- Add TESTING.md with comprehensive guide to the DSL and migration plan
- Add command_spec.py for command metadata and help generation
- Add Makefile targets: test-dsl, test-dsl-validate, test-dsl-lldb

0.1.0 (2026-01-17)
------------------
- Initial release
