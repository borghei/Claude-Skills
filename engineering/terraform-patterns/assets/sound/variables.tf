variable "name" {
  description = "Name prefix applied to every resource"
  type        = string
}

variable "admin_cidr" {
  description = "CIDR range allowed to reach SSH (VPN or office range)"
  type        = string
  default     = "10.20.0.0/16"
}

variable "db_password" {
  description = "Master password for the database; supplied by the caller"
  type        = string
  sensitive   = true
}
