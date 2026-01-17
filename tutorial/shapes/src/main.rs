#[derive(Debug)]
enum Power {
    Fire,
    Water,
    Air,
    Earth,
    Void,
}

#[derive(Debug)]
struct Monster {
    name: String,
    age: u8,
    power: Power
}

impl Monster {
    pub fn new(name: &str, age: u8, power: Power ) -> Self {
        Self {
            name: name.to_string(), age, power
        }
    }
}


fn main() {
    let mike = Monster::new("Mike", 23, Power::Air);
    println!("mike: {mike:?}");

    let mut vic = vec![9_u32, 8, 7, 6];  // len: 4, cap: 4
    let slice = &vic[2..];

    println!("vic      : {vic:?}");
    println!("vic slice: {slice:?}");

    vic.push(255);             // len 5, cap: ?
    let slice = &vic[2..];

    println!("vic      : {vic:?}");
    println!("vic slice: {slice:?}");

    println!("This is the end.");
}
