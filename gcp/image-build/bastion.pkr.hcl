packer {
  required_version = ">= 1.14.0, < 2.0.0"
  required_plugins {
    googlecompute = {
      source  = "github.com/hashicorp/googlecompute"
      version = "= 1.2.6"
    }
  }
}

variable "build_project_id" {
  type = string
}
variable "zone" {
  type = string
}
variable "build_subnetwork" {
  type = string
  validation {
    condition     = can(regex("^projects/[^/]+/regions/[^/]+/subnetworks/[^/]+$", var.build_subnetwork))
    error_message = "Provide the full path of an existing isolated build subnet."
  }
}
variable "builder_access_token" {
  type      = string
  sensitive = true
  validation {
    condition     = length(var.builder_access_token) > 20
    error_message = "Provide a short-lived access token for the bootstrap-managed Packer runner service account."
  }
}
variable "build_vm_service_account" {
  type = string
  validation {
    condition     = can(regex("^[^@]+@[^@]+[.]iam[.]gserviceaccount[.]com$", var.build_vm_service_account))
    error_message = "Provide the bootstrap-managed temporary build VM service account."
  }
}
variable "oslogin_ssh_username" {
  type = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9_]{0,31}$", var.oslogin_ssh_username))
    error_message = "Provide the exact POSIX username from the operator OS Login profile."
  }
}
variable "oslogin_ssh_private_key_file" {
  type = string
  validation {
    condition     = fileexists(var.oslogin_ssh_private_key_file)
    error_message = "Provide an existing private key whose public key was added to OS Login with a short TTL."
  }
}
variable "source_image" {
  type = string
  validation {
    condition     = can(regex("^projects/[a-z][a-z0-9-]+/global/images/[a-z][a-z0-9-]+$", var.source_image))
    error_message = "Use projects/PROJECT/global/images/NAME, never an image family."
  }
}
variable "image_name" {
  type = string
  validation {
    condition     = can(regex("^[a-z][-a-z0-9]{0,61}[a-z0-9]$", var.image_name))
    error_message = "Provide a unique, explicit GCE image name (2-63 characters)."
  }
}
variable "bundle_dir" {
  type = string
}
variable "bundle_manifest" {
  type = string
}

source "googlecompute" "bastion" {
  project_id                  = var.build_project_id
  access_token                = var.builder_access_token
  zone                        = var.zone
  source_image                = split("/", var.source_image)[4]
  source_image_project_id     = [split("/", var.source_image)[1]]
  image_name                  = var.image_name
  image_description           = "Offline Bastion tools; manifest SHA256 ${sha256(file(var.bundle_manifest))}"
  subnetwork                  = "https://www.googleapis.com/compute/v1/${var.build_subnetwork}"
  service_account_email       = var.build_vm_service_account
  scopes                      = ["https://www.googleapis.com/auth/cloud-platform"]
  machine_type                = "e2-standard-2"
  disk_size                   = 20
  disk_type                   = "pd-balanced"
  omit_external_ip            = true
  use_internal_ip             = true
  use_iap                     = true
  use_os_login                = true
  ssh_username                = var.oslogin_ssh_username
  ssh_private_key_file        = var.oslogin_ssh_private_key_file
  oslogin_ssh_username        = var.oslogin_ssh_username
  ssh_timeout                 = "10m"
  tags                        = ["bastion-image-build"]
  enable_secure_boot          = true
  enable_vtpm                 = true
  enable_integrity_monitoring = true
  max_run_duration_in_seconds = 3600
  instance_termination_action = "DELETE"
  metadata = {
    block-project-ssh-keys = "true"
    enable-oslogin         = "true"
    serial-port-enable     = "false"
  }
}

build {
  sources = ["source.googlecompute.bastion"]

  provisioner "shell" {
    inline = ["mkdir -p /tmp/bastion-image-build/bundle"]
  }
  provisioner "file" {
    source      = "${var.bundle_dir}/"
    destination = "/tmp/bastion-image-build/bundle/"
  }
  provisioner "file" {
    source      = var.bundle_manifest
    destination = "/tmp/bastion-image-build/manifest.json"
  }
  provisioner "file" {
    source      = "${path.root}/bundle.py"
    destination = "/tmp/bastion-image-build/bundle.py"
  }
  provisioner "shell" {
    inline = [
      "sudo python3 /tmp/bastion-image-build/bundle.py install --bundle /tmp/bastion-image-build/bundle --manifest /tmp/bastion-image-build/manifest.json --source-image '${var.source_image}'",
      "python3 /usr/local/share/bastion-image/bundle.py check-system --manifest /usr/local/share/bastion-image/manifest.json",
      "sudo rm -rf /tmp/bastion-image-build"
    ]
  }
  post-processor "manifest" {
    output = "bastion-build-manifest.json"
    custom_data = {
      source_image           = var.source_image
      bundle_manifest_sha256 = sha256(file(var.bundle_manifest))
    }
  }
}
