#!/bin/bash
cd /home/user/spike/forge/forge-gui
J=../forge-gui-desktop/target/forge-gui-desktop-2.0.17-SNAPSHOT-jar-with-dependencies.jar
s=$(date +%s); java -Xmx6g -jar $J sim -d elves.dck wizards.dck -D /home/user/spike/decks -f Commander -n 20 -s 42 -c 900 -q > /home/user/spike/t1v1.log 2>&1; echo "1v1 wall=$(( $(date +%s)-s ))" >> /home/user/spike/timing.txt
s=$(date +%s); java -Xmx6g -jar $J sim -d elves.dck wizards.dck dragons.dck deathtoll.dck -D /home/user/spike/decks -f Commander -n 20 -s 42 -c 900 -q > /home/user/spike/t4p.log 2>&1; echo "4p wall=$(( $(date +%s)-s ))" >> /home/user/spike/timing.txt
echo DONE >> /home/user/spike/timing.txt
