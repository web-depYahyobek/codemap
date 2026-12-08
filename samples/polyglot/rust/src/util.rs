pub trait Speak {
    fn speak(&self) -> String;
}

pub struct Greeter {
    pub prefix: String,
}

impl Greeter {
    pub fn new() -> Self {
        Greeter { prefix: String::from("Hello") }
    }
}

impl Speak for Greeter {
    fn speak(&self) -> String {
        format!("{}, world", self.prefix)
    }
}
