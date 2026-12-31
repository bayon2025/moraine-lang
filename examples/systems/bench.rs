fn main() {
    let mut state = std::env::args_os().count() as i32;
    for _ in 0..8_000_000 {
        state = (state * 251 + 17) % 65521;
    }
    println!("{}", state);
}
