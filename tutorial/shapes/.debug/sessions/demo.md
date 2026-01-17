---
title: demo
build: cargo build
binary: target/aarch64-apple-darwin/debug/rs-hours
recorded: 2026-01-29T14:11:33.632510
---

## Step 1: `c`
*at main.rs:27*

```rust
     24  
     25  
     26  fn main() {
->   27      let mike = Monster::new("Mike", 23, Power::Air);
     28      println!("mike: {mike:?}");
     29  
     30      let mut vic = vec![9_u32, 8, 7, 6];  // len: 4, cap: 4
```

**Why:** Continue

**Output:**
```
main.rs:27
```

<details>
<summary>LLDB equivalent</summary>

```
process continue
```
</details>

## Step 2: `n`
*at main.rs:28*

```rust
     25  
     26  fn main() {
     27      let mike = Monster::new("Mike", 23, Power::Air);
->   28      println!("mike: {mike:?}");
     29  
     30      let mut vic = vec![9_u32, 8, 7, 6];  // len: 4, cap: 4
     31      let slice = &vic[2..];
```

**Why:** Step over

**Output:**
```
main.rs:28
```

<details>
<summary>LLDB equivalent</summary>

```
thread step-over
```
</details>

## Step 3: `n`
*at main.rs:30*

```rust
     27      let mike = Monster::new("Mike", 23, Power::Air);
     28      println!("mike: {mike:?}");
     29  
->   30      let mut vic = vec![9_u32, 8, 7, 6];  // len: 4, cap: 4
     31      let slice = &vic[2..];
     32  
     33      println!("vic      : {vic:?}");
```

**Why:** Step over

**Output:**
```
main.rs:30
```

<details>
<summary>LLDB equivalent</summary>

```
thread step-over
```
</details>

## Step 4: `n`
*at main.rs:31*

```rust
     28      println!("mike: {mike:?}");
     29  
     30      let mut vic = vec![9_u32, 8, 7, 6];  // len: 4, cap: 4
->   31      let slice = &vic[2..];
     32  
     33      println!("vic      : {vic:?}");
     34      println!("vic slice: {slice:?}");
```

**Why:** Step over

**Output:**
```
main.rs:31
```

<details>
<summary>LLDB equivalent</summary>

```
thread step-over
```
</details>

## Step 5: `n`
*at main.rs:33*

```rust
     30      let mut vic = vec![9_u32, 8, 7, 6];  // len: 4, cap: 4
     31      let slice = &vic[2..];
     32  
->   33      println!("vic      : {vic:?}");
     34      println!("vic slice: {slice:?}");
     35  
     36      vic.push(255);             // len 5, cap: ?
```

**Why:** Step over

**Output:**
```
main.rs:33
```

<details>
<summary>LLDB equivalent</summary>

```
thread step-over
```
</details>

## Step 6: `rvec vic --watch -d`
*at main.rs:33*

```rust
     30      let mut vic = vec![9_u32, 8, 7, 6];  // len: 4, cap: 4
     31      let slice = &vic[2..];
     32  
->   33      println!("vic      : {vic:?}");
     34      println!("vic slice: {slice:?}");
     35  
     36      vic.push(255);             // len 5, cap: ?
```

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Output:**
```
vic: Vec<unsigned int> ptr=0x100a91d60 len=4 cap=4 (type_info)
[9, 8, 7, 6]
watch: vic (wp #1)
display: vic (hook #2)
```

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&vic)[0]  # ptr
expr -R -- ((uintptr_t*)&vic)[1]  # cap (or len, layout varies)
expr -R -- ((uintptr_t*)&vic)[2]  # len (or cap)
memory read -count N -format x ((uintptr_t*)&vic)[0]  # elements
```
</details>

## Step 7: `rslice slice`
*at main.rs:33*

```rust
     30      let mut vic = vec![9_u32, 8, 7, 6];  // len: 4, cap: 4
     31      let slice = &vic[2..];
     32  
->   33      println!("vic      : {vic:?}");
     34      println!("vic slice: {slice:?}");
     35  
     36      vic.push(255);             // len 5, cap: ?
```

**Why:** Inspect slice fat pointer (ptr + len) and elements

**Output:**
```
slice: &[u32] ptr=0x100a91d68 len=2 (type_info)
[7, 6]
```

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&slice)[0]  # ptr
expr -R -- ((uintptr_t*)&slice)[1]  # len
memory read -count N ((uintptr_t*)&slice)[0]  # elements
```
</details>

## Step 8: `rslice slice --watch`
*at main.rs:33*

```rust
     30      let mut vic = vec![9_u32, 8, 7, 6];  // len: 4, cap: 4
     31      let slice = &vic[2..];
     32  
->   33      println!("vic      : {vic:?}");
     34      println!("vic slice: {slice:?}");
     35  
     36      vic.push(255);             // len 5, cap: ?
```

**Why:** Inspect slice fat pointer (ptr + len) and elements

**Output:**
```
slice: &[u32] ptr=0x100a91d68 len=2 (type_info)
[7, 6]
```

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&slice)[0]  # ptr
expr -R -- ((uintptr_t*)&slice)[1]  # len
memory read -count N ((uintptr_t*)&slice)[0]  # elements
```
</details>

## Step 9: `rvec vic`
*at main.rs:34*

```rust
     31      let slice = &vic[2..];
     32  
     33      println!("vic      : {vic:?}");
->   34      println!("vic slice: {slice:?}");
     35  
     36      vic.push(255);             // len 5, cap: ?
     37      let slice = &vic[2..];
```

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Output:**
```
vic: Vec<unsigned int> ptr=0x100a91d60 len=4 cap=4 (type_info)
[9, 8, 7, 6]
```

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&vic)[0]  # ptr
expr -R -- ((uintptr_t*)&vic)[1]  # cap (or len, layout varies)
expr -R -- ((uintptr_t*)&vic)[2]  # len (or cap)
memory read -count N -format x ((uintptr_t*)&vic)[0]  # elements
```
</details>

## Step 10: `n`
*at main.rs:34*

```rust
     31      let slice = &vic[2..];
     32  
     33      println!("vic      : {vic:?}");
->   34      println!("vic slice: {slice:?}");
     35  
     36      vic.push(255);             // len 5, cap: ?
     37      let slice = &vic[2..];
```

**Why:** Step over

**Output:**
```
main.rs:34
```

<details>
<summary>LLDB equivalent</summary>

```
thread step-over
```
</details>

## Step 11: `rvec vic`
*at main.rs:36*

```rust
     33      println!("vic      : {vic:?}");
     34      println!("vic slice: {slice:?}");
     35  
->   36      vic.push(255);             // len 5, cap: ?
     37      let slice = &vic[2..];
     38  
     39      println!("vic      : {vic:?}");
```

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Output:**
```
vic: Vec<unsigned int> ptr=0x100a91d60 len=4 cap=4 (type_info)
[9, 8, 7, 6]
```

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&vic)[0]  # ptr
expr -R -- ((uintptr_t*)&vic)[1]  # cap (or len, layout varies)
expr -R -- ((uintptr_t*)&vic)[2]  # len (or cap)
memory read -count N -format x ((uintptr_t*)&vic)[0]  # elements
```
</details>

## Step 12: `n`
*at main.rs:36*

```rust
     33      println!("vic      : {vic:?}");
     34      println!("vic slice: {slice:?}");
     35  
->   36      vic.push(255);             // len 5, cap: ?
     37      let slice = &vic[2..];
     38  
     39      println!("vic      : {vic:?}");
```

**Why:** Step over

**Output:**
```
main.rs:36
```

<details>
<summary>LLDB equivalent</summary>

```
thread step-over
```
</details>

## Step 13: `rvec vic`
*at mod.rs:665*

```rust
    662          // change to `ptr.len() / size_of::<T>()`.
    663          self.ptr = Unique::from(ptr.cast());
    664          self.cap = unsafe { Cap::new_unchecked(cap) };
->  665      }
    666  
    667      /// # Safety
    668      /// - `elem_layout` must be valid for `self`, i.e. it must be the same `elem_layout` used to
```

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Error:** `could not interpret Vec`

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&vic)[0]  # ptr
expr -R -- ((uintptr_t*)&vic)[1]  # cap (or len, layout varies)
expr -R -- ((uintptr_t*)&vic)[2]  # len (or cap)
memory read -count N -format x ((uintptr_t*)&vic)[0]  # elements
```
</details>

## Step 14: `n`
*at mod.rs:665*

```rust
    662          // change to `ptr.len() / size_of::<T>()`.
    663          self.ptr = Unique::from(ptr.cast());
    664          self.cap = unsafe { Cap::new_unchecked(cap) };
->  665      }
    666  
    667      /// # Safety
    668      /// - `elem_layout` must be valid for `self`, i.e. it must be the same `elem_layout` used to
```

**Why:** Step over

**Output:**
```
mod.rs:665
```

<details>
<summary>LLDB equivalent</summary>

```
thread step-over
```
</details>

## Step 15: `rvec vic`
*at mod.rs:702*

```rust
    699  
    700          // SAFETY: `finish_grow` would have failed if `cap > isize::MAX`
    701          unsafe { self.set_ptr_and_cap(ptr, cap) };
->  702          Ok(())
    703      }
    704  
    705      /// # Safety
```

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Error:** `could not interpret Vec`

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&vic)[0]  # ptr
expr -R -- ((uintptr_t*)&vic)[1]  # cap (or len, layout varies)
expr -R -- ((uintptr_t*)&vic)[2]  # len (or cap)
memory read -count N -format x ((uintptr_t*)&vic)[0]  # elements
```
</details>

## Step 16: `rvec vic`
*at mod.rs:577*

```rust
    574      #[inline]
    575      unsafe fn grow_one(&mut self, elem_layout: Layout) {
    576          // SAFETY: Precondition passed to caller
->  577          if let Err(err) = unsafe { self.grow_amortized(self.cap.as_inner(), 1, elem_layout) } {
    578              handle_error(err);
    579          }
    580      }
```

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Error:** `could not interpret Vec`

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&vic)[0]  # ptr
expr -R -- ((uintptr_t*)&vic)[1]  # cap (or len, layout varies)
expr -R -- ((uintptr_t*)&vic)[2]  # len (or cap)
memory read -count N -format x ((uintptr_t*)&vic)[0]  # elements
```
</details>

## Step 17: `rvec vic`
*at mod.rs:337*

```rust
    334      pub(crate) fn grow_one(&mut self) {
    335          // SAFETY: All calls on self.inner pass T::LAYOUT as the elem_layout
    336          unsafe { self.inner.grow_one(T::LAYOUT) }
->  337      }
    338  
    339      /// The same as `reserve`, but returns on errors instead of panicking or aborting.
    340      pub(crate) fn try_reserve(
```

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Error:** `could not interpret Vec`

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&vic)[0]  # ptr
expr -R -- ((uintptr_t*)&vic)[1]  # cap (or len, layout varies)
expr -R -- ((uintptr_t*)&vic)[2]  # len (or cap)
memory read -count N -format x ((uintptr_t*)&vic)[0]  # elements
```
</details>

## Step 18: `rvec vic`
*at mod.rs:2673*

```rust
   2670          // This will panic or abort if we would allocate > isize::MAX bytes
   2671          // or if the length increment would overflow for zero-sized types.
   2672          if len == self.buf.capacity() {
-> 2673              self.buf.grow_one();
   2674          }
   2675          unsafe {
   2676              let end = self.as_mut_ptr().add(len);
```

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Error:** `could not interpret Vec`

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&vic)[0]  # ptr
expr -R -- ((uintptr_t*)&vic)[1]  # cap (or len, layout varies)
expr -R -- ((uintptr_t*)&vic)[2]  # len (or cap)
memory read -count N -format x ((uintptr_t*)&vic)[0]  # elements
```
</details>

## Step 19: `rvec vic`
*at mod.rs:2580*

```rust
   2577      #[rustc_confusables("push_back", "put", "append")]
   2578      pub fn push(&mut self, value: T) {
   2579          let _ = self.push_mut(value);
-> 2580      }
   2581  
   2582      /// Appends an element and returns a reference to it if there is sufficient spare capacity,
   2583      /// otherwise an error is returned with the element.
```

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Error:** `could not interpret Vec`

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&vic)[0]  # ptr
expr -R -- ((uintptr_t*)&vic)[1]  # cap (or len, layout varies)
expr -R -- ((uintptr_t*)&vic)[2]  # len (or cap)
memory read -count N -format x ((uintptr_t*)&vic)[0]  # elements
```
</details>

## Step 20: `rvec vic`
*at main.rs:39*

```rust
     36      vic.push(255);             // len 5, cap: ?
     37      let slice = &vic[2..];
     38  
->   39      println!("vic      : {vic:?}");
     40      println!("vic slice: {slice:?}");
     41  
     42      println!("This is the end.");
```

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Output:**
```
vic: Vec<unsigned int> ptr=0x100a91270 len=5 cap=8 (type_info)
[9, 8, 7, 6, 255]
```

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&vic)[0]  # ptr
expr -R -- ((uintptr_t*)&vic)[1]  # cap (or len, layout varies)
expr -R -- ((uintptr_t*)&vic)[2]  # len (or cap)
memory read -count N -format x ((uintptr_t*)&vic)[0]  # elements
```
</details>

## Step 21: `rvec vic`
*at main.rs:40*

```rust
     37      let slice = &vic[2..];
     38  
     39      println!("vic      : {vic:?}");
->   40      println!("vic slice: {slice:?}");
     41  
     42      println!("This is the end.");
     43  }
```

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Output:**
```
vic: Vec<unsigned int> ptr=0x100a91270 len=5 cap=8 (type_info)
[9, 8, 7, 6, 255]
```

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&vic)[0]  # ptr
expr -R -- ((uintptr_t*)&vic)[1]  # cap (or len, layout varies)
expr -R -- ((uintptr_t*)&vic)[2]  # len (or cap)
memory read -count N -format x ((uintptr_t*)&vic)[0]  # elements
```
</details>

## Step 22: `n`
*at main.rs:40*

```rust
     37      let slice = &vic[2..];
     38  
     39      println!("vic      : {vic:?}");
->   40      println!("vic slice: {slice:?}");
     41  
     42      println!("This is the end.");
     43  }
```

**Why:** Step over

**Output:**
```
main.rs:40
```

<details>
<summary>LLDB equivalent</summary>

```
thread step-over
```
</details>

## Step 23: `rslice slice`
*at main.rs:40*

```rust
     37      let slice = &vic[2..];
     38  
     39      println!("vic      : {vic:?}");
->   40      println!("vic slice: {slice:?}");
     41  
     42      println!("This is the end.");
     43  }
```

**Why:** Inspect slice fat pointer (ptr + len) and elements

**Output:**
```
slice: &[u32] ptr=0x100a91278 len=3 (type_info)
[7, 6, 255]
```

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&slice)[0]  # ptr
expr -R -- ((uintptr_t*)&slice)[1]  # len
memory read -count N ((uintptr_t*)&slice)[0]  # elements
```
</details>

## Step 24: `rvec vic`
*at main.rs:42*

```rust
     39      println!("vic      : {vic:?}");
     40      println!("vic slice: {slice:?}");
     41  
->   42      println!("This is the end.");
     43  }
```

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Output:**
```
vic: Vec<unsigned int> ptr=0x100a91270 len=5 cap=8 (type_info)
[9, 8, 7, 6, 255]
```

<details>
<summary>LLDB equivalent</summary>

```
expr -R -- ((uintptr_t*)&vic)[0]  # ptr
expr -R -- ((uintptr_t*)&vic)[1]  # cap (or len, layout varies)
expr -R -- ((uintptr_t*)&vic)[2]  # len (or cap)
memory read -count N -format x ((uintptr_t*)&vic)[0]  # elements
```
</details>
