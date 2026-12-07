#!/usr/bin/env node
// Executable entry point for the flatfinder CLI. The logic lives in flatfinder.js so that test
// runners can import it: a hashbang is only legal at the start of a file, and bundlers wrap
// modules in a function body where a hashbang is a syntax error.
import { main } from './flatfinder.js';

main().catch((e) => { console.error(e.message); process.exit(1); });
