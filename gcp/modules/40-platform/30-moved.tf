moved {
  from = google_compute_address.bastion
  to   = google_compute_address.bastion[0]
}

moved {
  from = google_compute_instance.bastion
  to   = google_compute_instance.bastion[0]
}
