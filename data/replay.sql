-- 受理时看得见多少条报障、涉及几户？仅用当时已核验且能映射到同一端口的来话。
WITH target AS (
    SELECT received_at, pon_id FROM calls JOIN access USING(account)
    WHERE case_id = 'SZ-001' AND verified = 1 AND trim(pon_id) <> ''
)
SELECT t.pon_id, count(*) AS calls, count(DISTINCT c.account) AS households
FROM target t
JOIN access a ON a.pon_id = t.pon_id
JOIN calls c ON c.account = a.account
WHERE c.verified = 1
  AND c.received_at BETWEEN datetime(t.received_at, '-30 minutes') AND t.received_at
GROUP BY t.pon_id;
