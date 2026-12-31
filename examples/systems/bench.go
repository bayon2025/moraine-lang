package main

import (
	"fmt"
	"os"
)

func main() {
	state := int32(len(os.Args))
	for i := 0; i < 8000000; i++ {
		state = (state*251 + 17) % 65521
	}
	fmt.Println(state)
}
