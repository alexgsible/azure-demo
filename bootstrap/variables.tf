variable "subscription_id" {
  type = string
}

variable "location" {
  type    = string
  default = "centralus"
}

variable "github_subject_prefix" {
  description = "e.g. repo:OWNER@OWNER_ID/REPO@REPO_ID (see README)"
  type        = string
  validation {
    condition     = startswith(var.github_subject_prefix, "repo:")
    error_message = "Must start with repo:"
  }
}

variable "budget_email" {
  description = "Leave empty to skip the budget."
  type        = string
  default     = ""
}

variable "budget_amount" {
  type    = number
  default = 10
}
