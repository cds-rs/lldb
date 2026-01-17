# Architecture Decision Records

This document captures key architectural decisions and discoveries for the lldb_rust debugging toolkit.

## ADR-001: Hexagonal Architecture for Debugger Commands

**Status:** Accepted

**Context:** LLDB commands need to read Rust type internals, but the LLDB API is complex and tightly coupled. We want testable, composable code.

**Decision:** Use hexagonal (ports & adapters) architecture:
- **Ports** (`ports.py`): Abstract interfaces (`Value`, `DebugContext`, `CommandExecutor`)
- **Adapters** (`adapters.py`): LLDB implementations (`LLDBValue`, `LLDBContext`)
- **Core** (`core/`): Pure functions operating on ports
- **Commands** (`hexarch/`): LLDB entry points composing core + adapters

**Consequences:**
- Core logic is testable without LLDB
- New debugger backends possible (though unlikely)
- Clear separation of concerns
- Slight overhead from abstraction layers

---

## ADR-002: Result Monad for Error Handling

**Status:** Accepted

**Context:** LLDB operations fail frequently (invalid pointers, missing symbols, optimized-out variables). Nested None checks make code hard to read.

**Decision:** Implement a `Result[T]` monad with:
- `Result.ok(value)` / `Result.err(message, **context)`
- `.map()`, `.flat_map()`, `.fold()` for composition
- Context capture for debugging

**Consequences:**
- Cleaner error propagation
- Errors include debug context
- Familiar pattern for functional programmers

---

## ADR-003: Query System for Type Navigation (Q)

**Status:** Accepted

**Context:** Navigating LLDB's type system requires many None checks and fallback paths. Different Rust versions have different internal layouts.

**Decision:** Create a jQuery-inspired fluent query API (`query.py`):

```python
# Old way
val = frame.EvaluateExpression(sym)
if not val.IsValid():
    return None
child = val.GetValueForExpressionPath(".0.pointer")
if not child or not child.IsValid():
    return None
ptr = child.GetValueAsUnsigned()

# New way
ptr = Q(frame, sym).nav(".0.pointer").unsigned().value

# With fallbacks
ptr = Q(frame, sym).nav_any([".0.pointer", ".pointer"]).unsigned().value
```

**Consequences:**
- Automatic None/error propagation
- Declarative path specifications with fallbacks
- Easy to add new navigation patterns
- Slight runtime overhead (acceptable for debugging)

---

## ADR-004: LLDB's Representation of Rust Box Types

**Status:** Discovered

**Context:** We needed to understand how LLDB represents Rust `Box<T>` to build smart type detection.

**Discovery:** LLDB represents Box differently based on whether T is sized:

| Box Type | LLDB Sees | Structure | Detection Strategy |
|----------|-----------|-----------|-------------------|
| `Box<i32>` | `int *` | Raw pointer | `q.is_pointer()` → true, `q.pointee_type()` → "int" |
| `Box<str>` | Full Rust type | `{data_ptr, length}` | `q.child("data_ptr")`, `q.child("length")` |
| `Box<[u8]>` | Full Rust type | `{data_ptr, length}` | Same as Box<str> |
| `Box<Point>` | `Point *` | Raw pointer | `q.pointee_type()` → "Point" |

**Key Insight:**
- Thin pointers (sized T): LLDB strips Rust wrapper, shows as `T *`
- Fat pointers (unsized T): LLDB preserves Rust type with named fields

**Implementation:**
```python
def detect_inner_type(q: Q) -> BoxInnerType:
    if q.is_pointer():
        # Thin pointer - get T from pointee_type()
        inner_name = q.pointee_type()
        byte_size = q.deref().byte_size()
        return BoxInnerType(name=inner_name, is_sized=True, ...)
    else:
        # Fat pointer - parse from type name, use field navigation
        inner_name = q.inner_type_name()  # "str" or "[u8]"
        return BoxInnerType(name=inner_name, is_sized=False, ...)
```

**Consequences:**
- Type detection works without string parsing for thin pointers
- Fat pointer navigation uses LLDB's field names directly
- Code handles both cases uniformly through Q API

---

## ADR-005: Template Arguments Not Exposed by LLDB

**Status:** Discovered

**Context:** We hoped to use `SBType.GetTemplateArgumentType()` to get the T in `Box<T>`.

**Discovery:** LLDB does not expose Rust generic type parameters as template arguments:
```
template_arg(0): None  # Even for Box<i32>
```

**Workaround:**
- For thin pointers: Use `pointee_type()` which works
- For fat pointers: Parse from type name string (e.g., "alloc::boxed::Box<str, ...>")

**Consequences:**
- Cannot rely on LLDB's template introspection for Rust
- Must use combination of pointer detection + string parsing
- String parsing is a fallback, not primary strategy

---

## ADR-006: C Type Name Mapping

**Status:** Accepted

**Context:** LLDB shows Rust primitives as C types (`int *` instead of `Box<i32>`).

**Decision:** Maintain a mapping from C to Rust type names:
```python
c_to_rust = {
    'int': 'i32', 'unsigned int': 'u32',
    'long': 'i64', 'unsigned long': 'u64',
    'short': 'i16', 'unsigned short': 'u16',
    'char': 'i8', 'unsigned char': 'u8',
    'float': 'f32', 'double': 'f64',
}
```

**Consequences:**
- Output shows Rust type names for user familiarity
- Mapping may need updates for different platforms/compilers

---

## ADR-007: Module Structure

**Status:** Accepted

**Context:** Original `hexarch.py` grew to 1800+ lines. Needed decomposition.

**Decision:** Split into focused modules:

```
lldb_rust/
├── result.py          # Result monad (no LLDB dep)
├── ports.py           # Protocol interfaces (no LLDB dep)
├── session.py         # Session recording (no LLDB dep)
├── adapters.py        # LLDB implementations
├── formatters.py      # Output formatting (no LLDB dep)
├── query.py           # Q query system
├── core/
│   ├── states.py      # State dataclasses
│   ├── readers.py     # Type readers
│   └── box_reader.py  # Smart Box reader
└── hexarch/
    ├── behaviors.py   # @cached, @diffable
    ├── hooks.py       # Display hooks
    ├── watchpoints.py # Watchpoint management
    ├── type_commands.py # Command factory
    ├── session_cmd.py # rsave, rshow, rclear
    └── helpers.py     # Helper commands
```

**Principles:**
- Files without LLDB dependency can be tested standalone
- Each file < 350 lines
- Single responsibility per module

**Consequences:**
- Clear dependency graph
- Easier to test and maintain
- Import structure reflects architecture

---

## ADR-008: Q Integration with Core Readers

**Status:** Accepted

**Context:** The core readers (`read_vec`, `read_string`, `read_str`, `read_slice`, `read_box`) had manual path fallback logic duplicating what Q already provides.

**Decision:** Refactor `core/readers.py` to use Q for type navigation:

```python
# Before: manual fallbacks
for path in [".buf.inner.ptr...", ".buf.ptr..."]:
    child = val.GetValueForExpressionPath(path)
    if child and child.IsValid(): break

# After: Q fluent API
fields = Q.from_value(val).vec_fields()
if fields.is_ok():
    ptr, ln, cap = fields.value
```

New Q methods added:
- `Q.from_value(value)` - Create Q from Value port object
- `Q.vec_fields()` - Extract (ptr, len, cap) with version fallbacks
- `Q.string_fields()` - Navigate through String's inner Vec
- `Q.slice_fields()` - Extract (ptr, len) for fat pointers

**Consequences:**
- ~30% less code in readers
- Single source of truth for navigation paths
- Raw memory fallback still available when Q fails
- Readers remain pure functions on ports

---

## ADR-009: Struct Reader Without Cycle Detection

**Status:** Accepted

**Context:** We want to read arbitrary Rust structs, recursively inspecting all fields. The question arose: do we need cycle detection or max-depth limits?

**Decision:** Rely on Rust's ownership model - no cycle detection needed for owned data.

**Rationale:**
- Rust's borrow checker prevents circular ownership: `struct A { b: B }` where B owns A is impossible
- Self-referential structs (`struct Node { next: Node }`) won't compile (infinite size)
- Cycles require indirection (`Rc<RefCell<T>>`) plus explicit unsafe or interior mutability
- For practical debugging, we traverse until we hit:
  - Primitives → read value
  - Pointers/Box/Rc → report address
  - Known types (Vec, String) → delegate to specialized readers

**Implementation:**
```python
def read_struct(ctx, sym):
    q = Q.from_value(ctx.eval(sym))
    fields = []
    for child in q.children():
        value = read_field_value(ctx, child, path)  # Dispatches by type
        fields.append(FieldInfo(child.name(), child.type_name(), value, ...))
    return StructState(q.type_name(), q.address(), q.byte_size(), fields)
```

**Consequences:**
- Simple recursive traversal, no visited set
- Naturally stops at pointer boundaries
- `Rc`/`Arc` cycles would show as pointer addresses (acceptable)
- Unsafe self-referential code might loop (rare edge case, not supported)

---

## Future Considerations

### Extend Q to Other Types
The query system should be extended to handle:
- `Option<T>` - discriminant checking + value extraction
- `Result<T, E>` - similar to Option
- `HashMap<K, V>` - complex internal structure

### LLDB Rust Plugin
The warning "This version of LLDB has no plugin for the language rust" suggests better Rust support could come. When it does:
- Template arguments might be exposed
- Type names might be more Rust-native
- Our abstractions should make adaptation easy

### Property-Based Testing
The pure functions in `core/` could benefit from property-based testing (hypothesis) to verify:
- Readers handle edge cases (null pointers, zero-length, etc.)
- Formatters produce valid output for all states
- Q navigation is consistent
