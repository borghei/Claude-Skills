module "network" {
  source = "git::https://example.com/infra/network.git"
}

module "queue" {
  source = "acme/queue/aws"
}

variable "Subnet_IDs" {
  default = ["subnet-a", "subnet-b"]
}

resource "aws_subnet" "private" {
  count      = length(var.Subnet_IDs)
  vpc_id     = "vpc-123"
  cidr_block = "10.0.${count.index}.0/24"
}
