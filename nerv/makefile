latest: Containerfile usr etc
	ssh -4 root@bootc-builder.acmuic.org "rm -rf bootc/nerv/"
	rsync -avzhP --exclude="*.iso" $(PWD)/ root@bootc-builder.acmuic.org:bootc/nerv/
	ssh -4 root@bootc-builder.acmuic.org "cd bootc/nerv/ && ./gen.sh $(@)"
	pssh -i -t 0 -p 4 -h nerv.ssh "bootc upgrade && reboot"

test:
	ssh root@bootc-builder.acmuic.org "rm -rf bootc/nerv/"
	rsync -avzhP --exclude="*.iso" $(PWD)/ root@bootc-builder.acmuic.org:bootc/nerv/
	ssh root@bootc-builder.acmuic.org "cd bootc/nerv/ && ./gen.sh $(@)"
.DEFAULT_GOAL := latest

all: both



