mod util;

use crate::util::{Greeter, Speak};

fn main() {
    let g = Greeter::new();
    println!("{}", g.speak());
}
