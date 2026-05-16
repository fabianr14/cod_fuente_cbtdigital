import sys

with open('core/views/citizen.py', 'r') as f:
    lines = f.readlines()

new_lines = []
skip = False
for i, line in enumerate(lines):
    if '@login_required' in line and i+1 < len(lines) and 'def agendar_turno' in lines[i+1]:
        new_lines.append(line)
        new_lines.append(lines[i+1])
        new_lines.append("    try:\n")
        # Find the end of the function
        j = i + 2
        while j < len(lines):
            # If line is not indented and not empty, it might be the next function
            if lines[j].strip() and not lines[j].startswith(' ') and not lines[j].startswith('\t') and not lines[j].startswith('@'):
                break
            # Look for the start of the next function
            if '@login_required' in lines[j] or 'def ' in lines[j]:
                break
            new_lines.append("        " + lines[j].lstrip())
            j += 1
        new_lines.append("    except Exception as e:\n")
        new_lines.append("        import logging, traceback\n")
        new_lines.append("        logger = logging.getLogger('auditoria')\n")
        new_lines.append("        logger.error(f'FATAL ERROR in agendar_turno: {traceback.format_exc()}')\n")
        new_lines.append("        from django.contrib import messages\n")
        new_lines.append("        from django.shortcuts import redirect\n")
        new_lines.append("        messages.error(request, 'Error interno del sistema.')\n")
        new_lines.append("        return redirect('home_ciudadano')\n")
        
        # Now skip the lines we already processed
        # Wait, I need to know where to resume.
        # Actually, let's just rewrite the whole function properly.
        pass

# This is getting complicated. I'll just rewrite the file with the correct content.
