set -e
cd /build
test ! -d port
cp -a stock port
while read p;do rm -f "port/$p";done < /w/deleted
cat /w/added /w/patched|grep -vFx -f /w/overlap |tar -C ext -cf - -T -|tar -C port -xf -
cp -a ext/home/lava/fluidd/sw.js port/home/lava/fluidd/
for p in $(grep -vE 'VERSION|pyc|/sw.js' /w/overlap);do
 for d in base stock ext;do sed 's/\r$//' $d/$p > /tmp/$d;done
 if ! git merge-file -p /tmp/stock /tmp/base /tmp/ext > port/$p;then echo CONFLICT "$p";grep -n -E '^(<<<<<<<|=======|>>>>>>>)' port/$p|head -12;fi
done
cp -p stock/etc/FULLVERSION port/etc/BASE_VERSION
echo 2.2.0-233-207.1 > port/etc/FULLVERSION
echo 2.2.0.262-233-207.1 > port/etc/BUILD_VERSION
