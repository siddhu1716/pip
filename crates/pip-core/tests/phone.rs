use pip_core::{migration::phone::PhoneTarget, Library};
use std::{fs, path::Path, process::Command};
use tempfile::tempdir;

#[test]
fn search_a_live_phone_receipt_and_recover_the_original_after_restart() {
    let dir = tempdir().unwrap();
    let library = Library::open(dir.path()).unwrap();
    assert!(library.search_phone_items("").unwrap().is_empty());
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let output = Command::new(if cfg!(windows) { "python" } else { "python3" })
        .args(["-c", r#"
import io, sys, zipfile
from pathlib import Path
from phone_learning import process_pending, receive_imessage
from saved_items import SavedItems
root=Path(sys.argv[1]); lib=SavedItems(root/'phone-inbox')
p=root/'lecture.pptx'
with zipfile.ZipFile(p,'w') as z:
    z.writestr('ppt/presentation.xml','<presentation/>')
    z.writestr('ppt/slides/slide1.xml','<s xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:t>Backpropagation</a:t></s>')
msg=dict(service='iMessage',from_number='sender',to_number='recipient',is_outbound=False,message_handle='fixture',media_url='synthetic')
print(receive_imessage(lib,msg,'sender','recipient',lambda url,folder:p))
assert process_pending(lib)==(1,0)
lib.message('another private desktop note','AIML')
"#])
        .arg(dir.path()).current_dir(root).output().unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let id = String::from_utf8(output.stdout).unwrap();
    let library = Library::open(dir.path()).unwrap();
    for term in ["backpropagation", "training", "AIML", ""] {
        let rows = library.search_phone_items(term).unwrap();
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].origins[0].origin, "iMessage");
        assert_eq!(rows[0].id, id.trim());
    }
    let PhoneTarget::File(copy) = library.phone_target(id.trim()).unwrap() else {
        panic!("expected a deck")
    };
    assert_eq!(
        fs::read(&copy).unwrap(),
        fs::read(dir.path().join("lecture.pptx")).unwrap()
    );
    fs::write(&copy, b"viewer edit").unwrap();
    library.phone_target(id.trim()).unwrap();
    assert_eq!(
        fs::read(&copy).unwrap(),
        fs::read(dir.path().join("lecture.pptx")).unwrap()
    );
    assert!(library.phone_target("../lecture.pptx").is_err());
}
