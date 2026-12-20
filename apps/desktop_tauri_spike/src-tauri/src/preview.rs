//! A private folder through which the backend hands pictures to the window.

use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use crate::protocol::{HostError, is_record_id};

const MAX_IMAGE_BYTES: u64 = 32 * 1024 * 1024;

pub struct PreviewFolder {
    path: PathBuf,
}

impl PreviewFolder {
    pub fn create() -> io::Result<Self> {
        let nanos = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_nanos());
        let name = format!("pyr-stateplot-preview-{}-{nanos}", std::process::id());
        let path = std::env::temp_dir().join(name);
        let mut builder = fs::DirBuilder::new();
        #[cfg(unix)]
        std::os::unix::fs::DirBuilderExt::mode(&mut builder, 0o700);
        builder.create(&path)?; // fails if it exists, so it is ours
        Ok(Self { path })
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    /// Read a picture once and remove it. Only names the backend makes are accepted.
    pub fn take(&self, name: &str) -> Result<Vec<u8>, HostError> {
        let missing = || HostError::new("image_missing", "The picture is not available");
        if !name.strip_suffix(".png").is_some_and(is_record_id) {
            return Err(HostError::invalid("Not a picture name"));
        }
        let path = self.path.join(name);
        let facts = fs::symlink_metadata(&path).map_err(|_| missing())?;
        if !facts.is_file() || facts.len() > MAX_IMAGE_BYTES {
            return Err(missing());
        }
        let bytes = fs::read(&path).map_err(|_| missing())?;
        let _ = fs::remove_file(&path);
        Ok(bytes)
    }
}

impl Drop for PreviewFolder {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.path);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const NAME: &str = "0d5f1c84-f8cf-4123-aa98-6b5005ae152c.png";

    #[test]
    fn a_picture_is_read_once_and_the_folder_is_removed() {
        let folder = PreviewFolder::create().unwrap();
        let path = folder.path().to_path_buf();
        fs::write(path.join(NAME), b"picture").unwrap();
        assert_eq!(folder.take(NAME).unwrap(), b"picture");
        assert_eq!(folder.take(NAME).unwrap_err().code, "image_missing");
        drop(folder);
        assert!(!path.exists());
    }

    #[test]
    fn other_names_are_refused() {
        let folder = PreviewFolder::create().unwrap();
        fs::write(folder.path().join("a.png"), b"x").unwrap();
        for name in ["a.png", "../a.png", "/etc/passwd", "", ".png", &format!("../{NAME}")] {
            assert_eq!(folder.take(name).unwrap_err().code, "invalid_params", "{name}");
        }
    }

    #[cfg(unix)]
    #[test]
    fn links_are_not_followed_and_the_folder_is_private() {
        use std::os::unix::fs::{PermissionsExt, symlink};
        let folder = PreviewFolder::create().unwrap();
        symlink("/etc/hosts", folder.path().join(NAME)).unwrap();
        assert_eq!(folder.take(NAME).unwrap_err().code, "image_missing");
        let mode = fs::metadata(folder.path()).unwrap().permissions().mode();
        assert_eq!(mode & 0o777, 0o700);
    }
}
