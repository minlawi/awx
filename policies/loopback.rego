package main

import rego.v1

# Helper 1: Match Lo0, lo0, Loopback0, or "Loopback 0"
is_lo0(name) if {
	replace(lower(name), " ", "") in {"lo0", "loopback0"}
}

# Helper 2: Validate an IPv4 address (four octets 0..255)
is_valid_ipv4(ip) if {
	regex.match(`^([0-9]{1,3}\.){3}[0-9]{1,3}$`, ip)
	octets := split(ip, ".")
	count(octets) == 4
	every o in octets {
		n := to_number(o)
		n >= 0
		n <= 255
	}
}

# Helper 3: Validate IPv4 with CIDR prefix (/0..32) or Cisco dotted mask
is_valid_ipv4_with_mask(raw) if {
	is_string(raw)
	ip_str := trim_space(raw)
	regex.match(`^([0-9]{1,3}\.){3}[0-9]{1,3}/[0-9]{1,2}$`, ip_str)
	parts := split(ip_str, "/")
	is_valid_ipv4(parts[0])
	prefix := to_number(parts[1])
	prefix >= 0
	prefix <= 32
}

is_valid_ipv4_with_mask(raw) if {
	is_string(raw)
	ip_str := trim_space(raw)
	regex.match(`^([0-9]{1,3}\.){3}[0-9]{1,3}\s+([0-9]{1,3}\.){3}[0-9]{1,3}$`, ip_str)
	parts := regex.split(`\s+`, ip_str)
	count(parts) == 2
	is_valid_ipv4(parts[0])
	is_valid_ipv4(parts[1])
}

# Helper 4: Check whether a string represents an IPv4 address (bare or masked)
is_ipv4_value(raw) if {
	is_string(raw)
	is_valid_ipv4(trim_space(raw))
}

is_ipv4_value(raw) if {
	is_valid_ipv4_with_mask(raw)
}

# Helper 5: Extract just the IP address (works for both Cisco and Juniper formats)
# "10.100.100.1 255.255.255.255" -> "10.100.100.1"
# "10.255.10.33/32"              -> "10.255.10.33"
get_ip(raw) := split(split(trim_space(raw), " ")[0], "/")[0]

# Rule 0: All loopback interfaces must use a valid IPv4 address with /prefix or mask
deny contains msg if {
	some file in input
	some iface in file.contents.loopback_interfaces
	not is_valid_ipv4_with_mask(iface.ipv4)

	msg := sprintf("%s (%s): '%v' is not a valid IPv4 address with /prefix or subnet mask", [
		file.path, iface.name, iface.ipv4,
	])
}

# Rule 1: Lo0 / Loopback 0 must use a /32 mask
deny contains msg if {
	some file in input
	some iface in file.contents.loopback_interfaces
	is_lo0(iface.name)
	is_string(iface.ipv4)

	ip_str := trim_space(iface.ipv4)
	not endswith(ip_str, "/32")
	not endswith(ip_str, " 255.255.255.255")

	msg := sprintf("%s (%s): '%s' must use a /32 or 255.255.255.255 mask", [
		file.path, iface.name, iface.ipv4,
	])
}

# Rule 2: Fail if two loopback interfaces share the same IP
deny contains msg if {
	some file1 in input
	some file2 in input
	some i, iface1 in file1.contents.loopback_interfaces
	some j, iface2 in file2.contents.loopback_interfaces

	# Avoid comparing an interface to itself or reporting the same pair twice
	sprintf("%s:%d", [file1.path, i]) < sprintf("%s:%d", [file2.path, j])

	is_string(iface1.ipv4)
	is_string(iface2.ipv4)
	ip := get_ip(iface1.ipv4)
	ip == get_ip(iface2.ipv4)

	msg := sprintf("Duplicate loopback IP '%s' in %s (%s) and %s (%s)", [
		ip, file1.path, iface1.name, file2.path, iface2.name,
	])
}

# Rule 3: Fail if a loopback IP conflicts with hosts.ini or another inventory IP
deny contains msg if {
	some lb_file in input
	some iface in lb_file.contents.loopback_interfaces
	is_string(iface.ipv4)
	ip := get_ip(iface.ipv4)

	some other_file in input
	other_file.path != lb_file.path
	not other_file.contents.loopback_interfaces

	walk(other_file.contents, [_, val])
	is_ipv4_value(val)
	get_ip(val) == ip

	msg := sprintf("Conflict: loopback IP '%s' in %s is already used in %s", [
		ip, lb_file.path, other_file.path,
	])
}

# Rule 4: Fail if two hosts in hosts.ini share the same IP
deny contains msg if {
	some file in input
	some i, ip1 in file.contents.hosts_ini_ips
	some j, ip2 in file.contents.hosts_ini_ips
	i < j
	trim_space(ip1) == trim_space(ip2)

	msg := sprintf("Duplicate host IP '%s' in %s", [ip1, file.path])
}

# Rule 5: Validate all IPs parsed from hosts.ini
deny contains msg if {
	some file in input
	some ip in file.contents.hosts_ini_ips
	not is_valid_ipv4(trim_space(ip))

	msg := sprintf("Invalid IPv4 address '%s' in %s", [ip, file.path])
}
