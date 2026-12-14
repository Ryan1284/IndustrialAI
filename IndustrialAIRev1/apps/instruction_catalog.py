"""Offline references for Logix built-ins and Structured Text constructs.
No custom AOI behavior or claims of controller execution are encoded here.
"""

CATALOG = {
    'ADD': (
        'https://www.rockwellautomation.com/en-in/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/compute-math-instructions/add--add-.html',
        'Adds A and B and stores the sum in the destination.',
    ),
    'ALM': (
        'https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/1756-rm006_-en-p.pdf#page=15',
        'Evaluates configured alarm conditions for an input, including level thresholds and rate of change. An instruction occurrence does not show an active alarm.',
    ),
    'AND': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/move-logical-instructions/bitwise-and--and-.html',
        'Bitwise AND sets result bits where both corresponding input bits are set. Structured Text also supports logical AND on Boolean expressions.',
    ),
    'BAND': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/move-logical-instructions/boolean-and--band-.html',
        'Boolean conjunction. The result is true when all participating Boolean inputs are true.',
    ),
    'BNOT': (
        'https://www.rockwellautomation.com/en-no/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/move-logical-instructions/boolean-not--bnot-.html',
        'Boolean inversion. A true input produces false and a false input produces true.',
    ),
    'BOR': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/38-00/contents-ditamap/instruction-set/move-logical-instructions/boolean-or--bor-.html',
        'Boolean inclusive disjunction. The result is true when at least one participating Boolean input is true.',
    ),
    'CLR': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/move-logical-instructions/clear--clr-.html',
        'Clears every bit of the destination.',
    ),
    'CMP': (
        'https://www.rockwellautomation.com/en-in/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/compare-instructions/compare--cmp-.html',
        'Tests a comparison expression and uses its Boolean result for the rung condition.',
    ),
    'CONCAT': (
        'https://www.rockwellautomation.com/en-ro/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/ascii-string-instructions/string-concatenate--concat-.html',
        'Combines the characters of A followed by B in the destination string. Check the available destination capacity.',
    ),
    'DIV': (
        'https://www.rockwellautomation.com/en-pl/docs/studio-5000-logix-designer/38-03/contents-ditamap/instruction-set/compute-math-instructions/divide--div-.html',
        'Divides A by B and stores the quotient. Check the operand types and divisor before interpreting the result.',
    ),
    'EQ': (
        'https://www.rockwellautomation.com/en-cz/docs/studio-5000-logix-designer/38-03/contents-ditamap/instruction-set/compare-instructions/equal-to--eq-.html',
        'Tests whether A equals B.',
    ),
    'FOR': (
        'https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm007_-en-p.pdf#page=25',
        'Structured Text counted loop. Iterates a control variable from a starting value toward a limit using the specified step.',
    ),
    'GE': (
        'https://www.rockwellautomation.com/en-in/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/compare-instructions/greater-than-or-equal-to--ge-.html',
        'Tests whether A is greater than or equal to B.',
    ),
    'GT': (
        'https://www.rockwellautomation.com/en-gb/docs/studio-5000-logix-designer/38-01/contents-ditamap/instruction-set/compare-instructions/greater-than--gt-.html',
        'Tests whether A is greater than B.',
    ),
    'IF': (
        'https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm007_-en-p.pdf#page=20',
        'Structured Text conditional construct. Executes the first true IF or ELSIF branch, or the optional ELSE branch if none is true.',
    ),
    'JMP': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/37-00/contents-ditamap/instruction-set/program-control-instructions/jump-to-label--jmp--and-label--lbl-.html',
        'When the rung is true, control transfers to the matching label in the routine. Code between the two locations may be skipped.',
    ),
    'JSR': (
        'https://www.rockwellautomation.com/en-id/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/program-control-instructions/jump-to-subroutine--jsr---subroutine--sbr---and-re.html',
        'Invokes the specified subroutine. Normal completion returns control to the caller. A source reference alone does not establish execution.',
    ),
    'LBL': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/37-00/contents-ditamap/instruction-set/program-control-instructions/jump-to-label--jmp--and-label--lbl-.html',
        'Marks a named destination for JMP. A label alone does not establish that a jump occurred.',
    ),
    'LE': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/compare-instructions/less-than-or-equal-to--le-.html',
        'Tests whether A is less than or equal to B.',
    ),
    'LIMIT': (
        'https://www.rockwellautomation.com/en-id/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/compare-instructions/limit--limit-.html',
        'With low at or below high, tests the inclusive interval. With low above high, passes values at or above low or at or below high.',
    ),
    'LPF': (
        'https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/1756-rm006_-en-p.pdf#page=384',
        'Reduces higher-frequency components above the configured cutoff. The filter settings affect the response.',
    ),
    'LT': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/37-01/contents-ditamap/instruction-set/compare-instructions/less-than--lt-.html',
        'Tests whether A is less than B.',
    ),
    'MID': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/ascii-string-instructions/middle-string--mid-.html',
        'Copies the requested number of characters from a one-based starting position into the destination string.',
    ),
    'MOD': (
        'https://www.rockwellautomation.com/en-pl/docs/studio-5000-logix-designer/38-03/contents-ditamap/instruction-set/compute-math-instructions/modulo--mod-.html',
        'Stores the remainder after dividing A by B. For a nonzero divisor the quotient is truncated toward zero before subtracting its product with B from A. For example, -7 MOD 3 gives -1.',
    ),
    'MOVE': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/move-logical-instructions/move--move-.html',
        'Copies the source value to the destination when enabled. Check destination type and range before assuming the value is preserved. MOV is the earlier spelling.',
    ),
    'NOP': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/program-control-instructions/no-operation--nop-.html',
        'Placeholder on a ladder rung. It performs no data operation.',
    ),
    'NOT': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/38-01/contents-ditamap/instruction-set/move-logical-instructions/bitwise-not--not-.html',
        'Complements the input bits. In a Boolean expression, NOT reverses the truth value.',
    ),
    'OR': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/move-logical-instructions/bitwise-inclusive-or--or-.html',
        'Bitwise inclusive OR sets result bits where either or both input bits are set. Structured Text also supports logical OR on Boolean expressions.',
    ),
    'OTE': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/38-02/contents-ditamap/instruction-set/bit-instructions1/output-energize--ote-11.html',
        'During normal rung evaluation, writes the rung condition to the addressed bit, including clearing it on a false condition.',
    ),
    'OTL': (
        'https://www.rockwellautomation.com/en-mde/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/bit-instructions1/output-latch--otl-1.html',
        'A true rung sets the addressed bit. A false rung leaves the bit unchanged. Other writers may change it.',
    ),
    'OTU': (
        'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/bit-instructions1/output-unlatch--otu-.html',
        'A true rung clears the addressed bit. A false rung leaves the bit unchanged.',
    ),
    'SCL': (
        'https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/1756-rm006_-en-p.pdf#page=134',
        'Converts an input from its configured raw range into the configured scaled range.',
    ),
    'SUB': (
        'https://www.rockwellautomation.com/en-pl/docs/studio-5000-logix-designer/38-03/contents-ditamap/instruction-set/compute-math-instructions/subtract--sub-.html',
        'Subtracts B from A and stores the difference in the destination.',
    ),
    'TOFR': (
        'https://www.rockwellautomation.com/en-gb/docs/studio-5000-logix-designer/38-03/contents-ditamap/instruction-set/timer-and-counter-instructions/timer-off-delay-with-reset--tofr-.html',
        'Nonretentive off-delay with a reset input. Times while TimerEnable is false. Reset clears EN, TT and DN and sets ACC to PRE.',
    ),
    'TONR': (
        'https://www.rockwellautomation.com/en-dk/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/timer-and-counter-instructions/timer-on-delay-with-reset--tonr-.html',
        'Nonretentive on-delay with a reset input. Accumulates while TimerEnable is true. Reset clears EN, TT and DN and sets ACC to zero.',
    ),
    'TOT': (
        'https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/1756-rm006_-en-p.pdf#page=146',
        'Accumulates an analog input over time using the configured time scale.',
    ),
    'XIC': (
        'https://www.rockwellautomation.com/en-mde/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/bit-instructions1/examine-if-closed--xic-1.html',
        'Passes an incoming true rung condition when the addressed bit is set.',
    ),
    'XIO': (
        'https://www.rockwellautomation.com/en-mde/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/bit-instructions1/examine-if-open--xio-1.html',
        'Passes an incoming true rung condition when the addressed bit is clear.',
    ),
}

# These are positional schemas for complete ladder calls only.
LAYOUTS = {
    'ADD': ('Source A', 'Source B', 'Destination'),
    'AND': ('Source A', 'Source B', 'Destination'),
    'CLR': ('Destination',),
    'CMP': ('Comparison expression',),
    'CONCAT': ('Source A', 'Source B', 'Destination'),
    'DIV': ('Dividend', 'Divisor', 'Quotient destination'),
    'EQ': ('Source A', 'Source B'),
    'GE': ('Source A', 'Source B'),
    'GT': ('Source A', 'Source B'),
    'JMP': ('Target label',),
    'LBL': ('Label',),
    'LE': ('Source A', 'Source B'),
    'LIMIT': ('Low limit', 'Test value', 'High limit'),
    'LT': ('Source A', 'Source B'),
    'MID': ('Source string', 'Character count', 'Start position', 'Destination string'),
    'MOD': ('Dividend', 'Divisor', 'Remainder destination'),
    'MOVE': ('Source', 'Destination'),
    'NOT': ('Source', 'Destination'),
    'OR': ('Source A', 'Source B', 'Destination'),
    'OTE': ('Bit',),
    'OTL': ('Bit',),
    'OTU': ('Bit',),
    'SUB': ('Minuend', 'Subtrahend', 'Destination'),
    'XIC': ('Bit',),
    'XIO': ('Bit',),
}

# Only normalize spellings verified for these particular instructions.
ALIASES = {'MOV':'MOVE', 'NEQ':'NE', 'BAND__F':'BAND', 'BNOT__F':'BNOT', 'EQ__F':'EQ'}


def canonical(name):
    return ALIASES.get(name, name)
