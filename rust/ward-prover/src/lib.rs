//! One prover per WebAssembly instance. The host writes a 32-byte key and
//! optionally its 32-byte value digest to the input area between calls.
//! Output stays valid until the next call that produces a root or proof.

use std::cell::RefCell;
use trezor_ward::trie::{Hashable, Sha256, Tree};

type Digest = [u8; 32];

#[derive(Clone, Copy)]
struct Committed(Digest);

impl Hashable<Sha256> for Committed {
    fn digest(&self) -> Digest {
        self.0
    }
}

#[derive(Default)]
struct Prover {
    key: Digest,
    commit: Digest,
    tree: Tree<Digest, Committed, Sha256>,
    output: Vec<u8>,
}

thread_local! {
    static PROVER: RefCell<Prover> = RefCell::default();
}

#[unsafe(no_mangle)]
pub extern "C" fn key_ptr() -> *mut u8 {
    PROVER.with_borrow_mut(|p| p.key.as_mut_ptr())
}

#[unsafe(no_mangle)]
pub extern "C" fn commit_ptr() -> *mut u8 {
    PROVER.with_borrow_mut(|p| p.commit.as_mut_ptr())
}

#[unsafe(no_mangle)]
pub extern "C" fn output_ptr() -> *const u8 {
    PROVER.with_borrow(|p| p.output.as_ptr())
}

#[unsafe(no_mangle)]
pub extern "C" fn set() {
    PROVER.with_borrow_mut(|p| {
        p.tree.set(p.key, Committed(p.commit));
    });
}

#[unsafe(no_mangle)]
pub extern "C" fn remove() {
    PROVER.with_borrow_mut(|p| {
        p.tree.remove(&p.key);
    });
}

#[unsafe(no_mangle)]
pub extern "C" fn root() -> usize {
    PROVER.with_borrow_mut(|p| {
        p.output = p.tree.root().to_vec();
        p.output.len()
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn rebuild_root() -> usize {
    PROVER.with_borrow_mut(|p| {
        let rebuilt = Tree::<_, _, Sha256>::from_entries(p.tree.iter().map(|(k, v)| (*k, *v)));
        p.output = rebuilt.root().to_vec();
        p.output.len()
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn prove() -> usize {
    PROVER.with_borrow_mut(|p| {
        p.output = p.tree.prove(&p.key).into_bytes();
        p.output.len()
    })
}
