// Test program for lldb_rust commands
// Build: cargo build
// Test:  lldb target/debug/test_harness -s ../test.lldb

#[inline(never)]
fn test_str(s: &str) {
    println!("str: {}", s);  // line 7 - breakpoint here
}

#[inline(never)]
fn test_string(s: String) {
    println!("string: {}", s);  // line 12
}

#[inline(never)]
fn test_vec(v: Vec<u32>) {
    println!("vec: {:?}", v);  // line 17
}

#[inline(never)]
fn test_slice(s: &[u32]) {
    println!("slice: {:?}", s);  // line 22
}

#[inline(never)]
fn test_box(b: Box<i32>) {
    println!("box: {:?}", b);  // line 27
}

#[inline(never)]
fn test_box_str(b: Box<str>) {
    println!("box_str: {}", b);  // line 32
}

#[inline(never)]
fn test_box_slice(b: Box<[u8]>) {
    println!("box_slice: {:?}", b);  // line 37
}

#[inline(never)]
fn test_box_vec(b: Box<Vec<i32>>) {
    println!("box_vec: {:?}", b);  // line 42
}

#[derive(Debug)]
struct Point { x: i32, y: i32 }

#[derive(Debug)]
struct Person {
    name: String,
    age: u32,
    location: Point,
    scores: Vec<i32>,
}

#[inline(never)]
fn test_box_struct(b: Box<Point>) {
    println!("box_struct: {:?}", b);  // line 50
}

#[inline(never)]
fn test_struct(p: &Person) {
    println!("person: {:?}", p);
}

#[inline(never)]
fn test_watch_realloc() {
    let mut v: Vec<u32> = Vec::with_capacity(2);
    v.push(1);
    v.push(2);
    // breakpoint here: rvec v --watch, then continue
    println!("before realloc: {:?} cap={}", v, v.capacity());  // line 40

    // This should trigger reallocation (capacity 2 -> more)
    v.push(3);
    v.push(4);
    v.push(5);

    // breakpoint here to see the watchpoint hit
    println!("after realloc: {:?} cap={}", v, v.capacity());  // line 47
}

fn main() {
    // &str
    let greeting: &str = "hello world";
    test_str(greeting);

    // String
    let owned = String::from("owned string");
    test_string(owned);

    // Vec<u32>
    let mut numbers = vec![1_u32, 2, 3, 4, 5];
    test_vec(numbers.clone());

    // Slice
    let slice = &numbers[1..4];
    test_slice(slice);

    // Box<i32>
    let boxed = Box::new(42_i32);
    test_box(boxed);

    // Box<str>
    let boxed_str: Box<str> = "boxed string".into();
    test_box_str(boxed_str);

    // Box<[u8]> - slice
    let boxed_slice: Box<[u8]> = vec![0xDE, 0xAD, 0xBE, 0xEF].into_boxed_slice();
    test_box_slice(boxed_slice);

    // Box<Vec<i32>> - box containing vec
    let boxed_vec = Box::new(vec![10, 20, 30]);
    test_box_vec(boxed_vec);

    // Box<Point> - box containing struct
    let boxed_struct = Box::new(Point { x: 100, y: 200 });
    test_box_struct(boxed_struct);

    // Nested struct for rstruct testing
    let person = Person {
        name: String::from("Alice"),
        age: 30,
        location: Point { x: 10, y: 20 },
        scores: vec![95, 87, 92],
    };
    test_struct(&person);

    // Mutation for diff testing
    numbers.push(6);
    numbers.push(7);
    test_vec(numbers.clone());

    // Watch reallocation test
    test_watch_realloc();

    println!("done");
}
