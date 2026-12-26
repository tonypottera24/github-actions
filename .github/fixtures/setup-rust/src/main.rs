fn fixture_value() -> u8 {
    42
}

fn main() {
    println!("{}", itoa::Buffer::new().format(fixture_value()));
}

#[cfg(test)]
mod tests {
    #[test]
    fn returns_the_fixture_value() {
        assert_eq!(super::fixture_value(), 42);
    }
}
