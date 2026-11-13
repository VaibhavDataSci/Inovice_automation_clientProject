import pytest
from pathlib import Path
from backend.app.services.storage import LocalStorageService


def test_save_and_retrieve_file(test_storage):
    content = b"%PDF-1.4 Mock PDF Content For Testing Invoice Storage"
    filename = "sample_invoice.pdf"

    saved_path = test_storage.save_file(content=content, filename=filename, subfolder="pdfs")
    assert saved_path == "pdfs/sample_invoice.pdf"
    assert test_storage.file_exists(saved_path) is True

    retrieved = test_storage.get_file(saved_path)
    assert retrieved == content


def test_delete_file(test_storage):
    content = b"temporary export file"
    filename = "temp_export.xlsx"

    saved_path = test_storage.save_file(content=content, filename=filename, subfolder="exports")
    assert test_storage.file_exists(saved_path) is True

    deleted = test_storage.delete_file(saved_path)
    assert deleted is True
    assert test_storage.file_exists(saved_path) is False

    # Deleting non-existent file returns False
    assert test_storage.delete_file("exports/does_not_exist.xlsx") is False


def test_path_traversal_prevention(test_storage):
    with pytest.raises(ValueError, match="Path traversal detected"):
        test_storage.get_file("../../etc/passwd")


def test_persistence_across_restart(temp_dir):
    """Simulates saving a file, restarting the service, and retrieving it."""
    storage_dir = str(temp_dir / "persistent_storage")

    # Instance 1: Saves file
    service1 = LocalStorageService(base_dir=storage_dir)
    test_content = b"%PDF-1.4 Durable invoice payload that must survive reboot"
    rel_path = service1.save_file(content=test_content, filename="durable_inv.pdf", subfolder="pdfs")

    # Destroy instance 1
    del service1

    # Instance 2: Brand new instance simulating service reboot
    service2 = LocalStorageService(base_dir=storage_dir)
    assert service2.file_exists(rel_path) is True
    retrieved_content = service2.get_file(rel_path)
    assert retrieved_content == test_content

