################################################################################
#
# python-pygame-ce
#
################################################################################

PYTHON_PYGAME_CE_VERSION = 2.5.9
PYTHON_PYGAME_CE_SOURCE = pygame_ce-$(PYTHON_PYGAME_CE_VERSION).tar.gz
PYTHON_PYGAME_CE_SITE = https://files.pythonhosted.org/packages/1f/13/2280636da97b21bba4affc29b924c4f1ca1700cf2e0b16d34946e3faefb3
PYTHON_PYGAME_CE_LICENSE = LGPL-2.1+
PYTHON_PYGAME_CE_LICENSE_FILES = docs/LGPL.txt
PYTHON_PYGAME_CE_DEPENDENCIES = \
	host-pkgconf host-python-cython python3 \
	freetype sdl2 sdl2_image sdl2_mixer sdl2_ttf

# Built with meson itself, as Buildroot's numpy is, so it finds the device's Python.
PYTHON_PYGAME_CE_CONF_ENV = \
	_PYTHON_SYSCONFIGDATA_NAME=$(PKG_PYTHON_SYSCONFIGDATA_NAME) \
	PYTHONPATH="$(PYTHON3_PATH)"
PYTHON_PYGAME_CE_NINJA_ENV = PYTHONPATH="$(PYTHON3_PATH)"

# stripped: without the examples, tests and docs
PYTHON_PYGAME_CE_CONF_OPTS = -Dmidi=disabled -Dstripped=true

$(eval $(meson-package))
